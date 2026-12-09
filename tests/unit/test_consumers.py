import json
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from unit_support import (
    FIXED_NOW,
    PRESIGNED_URL,
    FakePublisher,
    FakeRepository,
    FakeStorage,
    envelope_dict,
    order_payload,
    product_payload,
    report_payload,
)

from report.consumers import ConsumerContext, dispatch
from report.envelope import MalformedEventError, parse_envelope


def to_envelope(event_type: str, payload: dict, occurred_at: str = "2026-12-07T09:15:30Z"):
    return parse_envelope(json.dumps(envelope_dict(event_type, payload, occurred_at=occurred_at)))


def logged_events(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [str(record.event) for record in caplog.records if hasattr(record, "event")]


def test_dispatch_should_upsert_product_when_product_changed(
    context: ConsumerContext, repository: FakeRepository
) -> None:
    payload = product_payload(name="Tea", productVersion=5)

    dispatch(to_envelope("ProductChanged", payload), context)

    assert repository.products == [(payload["productId"], "Tea", 5)]
    assert repository.orders == []


def test_dispatch_should_log_stale_ignored_when_product_version_is_not_newer(
    context: ConsumerContext, repository: FakeRepository, caplog: pytest.LogCaptureFixture
) -> None:
    repository.applied = False

    dispatch(to_envelope("ProductChanged", product_payload()), context)

    assert "PRODUCT_STALE_IGNORED" in logged_events(caplog)
    assert "PRODUCT_UPSERTED" not in logged_events(caplog)


def test_dispatch_should_log_upserted_when_product_applied(
    context: ConsumerContext, caplog: pytest.LogCaptureFixture
) -> None:
    dispatch(to_envelope("ProductChanged", product_payload()), context)

    assert "PRODUCT_UPSERTED" in logged_events(caplog)


def test_dispatch_should_insert_order_with_sale_time_from_occurred_at_when_order_accepted(
    context: ConsumerContext, repository: FakeRepository
) -> None:
    payload = order_payload()

    dispatch(to_envelope("OrderAccepted", payload, occurred_at="2026-11-30T23:59:59+00:00"), context)

    [(order_id, client_id, sold_at, lines)] = repository.orders
    assert (order_id, client_id) == (payload["orderId"], payload["clientId"])
    assert sold_at == datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC)
    assert len(lines) == 1
    assert lines[0].quantity == Decimal(2)
    assert repository.products == []


def test_dispatch_should_use_utc_sale_time_when_occurred_at_has_offset(
    context: ConsumerContext, repository: FakeRepository
) -> None:
    dispatch(to_envelope("OrderAccepted", order_payload(), occurred_at="2026-12-01T02:00:00+05:00"), context)

    assert repository.orders[0][2] == datetime(2026, 11, 30, 21, 0, tzinfo=UTC)


def test_dispatch_should_log_duplicate_when_order_already_stored(
    context: ConsumerContext, repository: FakeRepository, caplog: pytest.LogCaptureFixture
) -> None:
    repository.applied = False

    dispatch(to_envelope("OrderAccepted", order_payload()), context)

    assert "ORDER_DUPLICATE_IGNORED" in logged_events(caplog)


def test_dispatch_should_fetch_render_store_and_publish_when_report_requested(
    context: ConsumerContext,
    storage: FakeStorage,
    publisher: FakePublisher,
    database,
    pipeline_calls: list,
) -> None:
    payload = report_payload()

    dispatch(to_envelope("ReportRequested", payload), context)

    assert pipeline_calls == [
        ("fetch", database.connection, payload["clientId"], date(2026, 11, 1), date(2026, 11, 30)),
        ("render", "report-data", FIXED_NOW),
    ]
    assert storage.stored == [(payload["requestId"], b"%PDF-fake")]
    assert publisher.published == [
        (
            payload["requestId"],
            payload["clientId"],
            "sales-by-product",
            PRESIGNED_URL,
            FIXED_NOW.replace(hour=10),
        )
    ]


def test_dispatch_should_drop_request_without_side_effects_when_report_type_unknown(
    context: ConsumerContext,
    storage: FakeStorage,
    publisher: FakePublisher,
    pipeline_calls: list,
    caplog: pytest.LogCaptureFixture,
) -> None:
    dispatch(to_envelope("ReportRequested", report_payload(reportType="inventory")), context)

    assert storage.stored == []
    assert publisher.published == []
    assert pipeline_calls == []
    assert "REPORT_TYPE_UNKNOWN" in logged_events(caplog)


def test_dispatch_should_not_publish_when_storing_fails(context: ConsumerContext, publisher: FakePublisher) -> None:
    class FailingStorage:
        def store(self, request_id: str, pdf: bytes):
            raise OSError("bucket unavailable")

    failing = ConsumerContext(**{**context.__dict__, "storage": FailingStorage()})

    with pytest.raises(OSError, match="bucket unavailable"):
        dispatch(to_envelope("ReportRequested", report_payload()), failing)

    assert publisher.published == []


def test_dispatch_should_drop_event_without_side_effects_when_event_type_unknown(
    context: ConsumerContext,
    repository: FakeRepository,
    storage: FakeStorage,
    publisher: FakePublisher,
    caplog: pytest.LogCaptureFixture,
) -> None:
    dispatch(to_envelope("ClientChanged", {"clientId": "x"}), context)

    assert (repository.products, repository.orders, storage.stored, publisher.published) == ([], [], [], [])
    assert logged_events(caplog) == ["EVENT_IGNORED_UNKNOWN_TYPE"]


@pytest.mark.parametrize(
    ("event_type", "payload"),
    [
        ("ProductChanged", {}),
        ("OrderAccepted", {"orderId": "x"}),
        ("ReportRequested", {"requestId": "x"}),
        ("OrderAccepted", order_payload(lines=[{"quantity": 2}])),
        ("ReportRequested", report_payload(**{"from": "2026-12-01", "to": "2026-11-01"})),
    ],
)
def test_dispatch_should_raise_malformed_event_when_payload_is_invalid(
    context: ConsumerContext, repository: FakeRepository, event_type: str, payload: dict
) -> None:
    with pytest.raises(MalformedEventError):
        dispatch(to_envelope(event_type, payload), context)

    assert repository.products == [] and repository.orders == []
