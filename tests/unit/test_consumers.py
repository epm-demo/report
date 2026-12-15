import json
from datetime import date
from decimal import Decimal

import pytest
from unit_support import (
    FIXED_NOW,
    PRESIGNED_URL,
    FakeDatabase,
    FakePublisher,
    FakeRepository,
    FakeSns,
    FakeStorage,
    envelope_body,
    order_payload,
    product_payload,
    report_payload,
)

from report.consumers import ConsumerContext, dispatch
from report.envelope import Envelope, parse_envelope
from report.publisher import ReportReadyPublisher


def to_envelope(event_type: str, payload: dict) -> Envelope:
    return parse_envelope(envelope_body(event_type, payload))


def test_dispatch_should_upsert_product_when_product_changed(
    context: ConsumerContext, repository: FakeRepository
) -> None:
    payload = product_payload(name="Tea", productVersion=5)

    dispatch(to_envelope("ProductChanged", payload), context)

    assert repository.products == [(payload["productId"], "Tea", 5)]
    assert repository.orders == []


def test_dispatch_should_insert_order_with_its_lines_when_order_accepted(
    context: ConsumerContext, repository: FakeRepository
) -> None:
    payload = order_payload()

    dispatch(to_envelope("OrderAccepted", payload), context)

    [(order_id, client_id, _, lines)] = repository.orders
    assert (order_id, client_id) == (payload["orderId"], payload["clientId"])
    assert [line.quantity for line in lines] == [Decimal(2)]
    assert repository.products == []


def test_dispatch_should_fetch_render_store_and_publish_when_report_requested(
    context: ConsumerContext,
    storage: FakeStorage,
    publisher: FakePublisher,
    database: FakeDatabase,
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
        (payload["requestId"], payload["clientId"], "sales-by-product", PRESIGNED_URL, FIXED_NOW.replace(hour=10))
    ]


def test_dispatch_should_publish_report_ready_with_same_event_id_when_report_requested_is_redelivered(
    context: ConsumerContext, sns: FakeSns
) -> None:
    payload = report_payload()
    redelivery = ConsumerContext(
        **{**context.__dict__, "publisher": ReportReadyPublisher(sns, "events", "arn:test:events", lambda: FIXED_NOW)}
    )
    envelope = to_envelope("ReportRequested", payload)

    dispatch(envelope, redelivery)
    dispatch(envelope, redelivery)

    published = [json.loads(call["Message"]) for call in sns.publish_calls]
    assert len(published) == 2
    assert published[0]["eventId"] == published[1]["eventId"]
    assert [event["payload"]["requestId"] for event in published] == [payload["requestId"]] * 2


def test_dispatch_should_not_publish_when_storing_fails(context: ConsumerContext, publisher: FakePublisher) -> None:
    class FailingStorage:
        def store(self, request_id: str, pdf: bytes):
            raise OSError("bucket unavailable")

    failing = ConsumerContext(**{**context.__dict__, "storage": FailingStorage()})

    with pytest.raises(OSError, match="bucket unavailable"):
        dispatch(to_envelope("ReportRequested", report_payload()), failing)

    assert publisher.published == []


def test_dispatch_should_drop_event_without_side_effects_when_event_type_unknown(
    context: ConsumerContext, repository: FakeRepository, storage: FakeStorage, publisher: FakePublisher
) -> None:
    dispatch(to_envelope("ClientChanged", {"clientId": "x"}), context)

    assert (repository.products, repository.orders, storage.stored, publisher.published) == ([], [], [], [])
