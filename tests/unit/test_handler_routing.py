import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from unit_support import (
    FakeConnection,
    FakeDatabase,
    FakeRepository,
    FakeS3,
    FakeSns,
    envelope_body,
    line_payload,
    new_id,
    order_payload,
    product_payload,
    record,
    report_payload,
)

from report.handler import Dependencies, process_batch
from report.publisher import ReportReadyPublisher
from report.storage import ReportStorage


@pytest.fixture
def deps(repository: FakeRepository, database: FakeDatabase, s3: FakeS3, sns: FakeSns, fixed_clock) -> Dependencies:
    return Dependencies(
        database=database,
        repository=repository,
        storage=ReportStorage(s3, "bucket", 3600, clock=fixed_clock),
        publisher=ReportReadyPublisher(sns, "events", "arn:test:events", clock=fixed_clock),
        clock=fixed_clock,
    )


def failed_ids(result: dict) -> list[str]:
    return [item["itemIdentifier"] for item in result["batchItemFailures"]]


@pytest.mark.parametrize("event", [{"Records": []}, {}])
def test_process_batch_should_return_empty_failures_when_event_has_no_records(deps: Dependencies, event: dict) -> None:
    assert process_batch(event, deps) == {"batchItemFailures": []}


def test_process_batch_should_route_product_changed_to_upsert(deps: Dependencies, repository: FakeRepository) -> None:
    payload = product_payload(name="Tea", productVersion=4)

    result = process_batch({"Records": [record(envelope_body("ProductChanged", payload))]}, deps)

    assert result == {"batchItemFailures": []}
    assert repository.products == [(payload["productId"], "Tea", 4)]
    assert repository.orders == []


def test_process_batch_should_route_order_accepted_with_occurred_at_as_sale_time(
    deps: Dependencies, repository: FakeRepository
) -> None:
    payload = order_payload(lines=[line_payload(quantity="1.5")])

    result = process_batch({"Records": [record(envelope_body("OrderAccepted", payload))]}, deps)

    assert result == {"batchItemFailures": []}
    [(order_id, client_id, sold_at, lines)] = repository.orders
    assert (order_id, client_id) == (payload["orderId"], payload["clientId"])
    assert sold_at == datetime(2026, 12, 7, 9, 15, 30, tzinfo=UTC)
    assert lines[0].quantity == Decimal("1.5")
    assert repository.products == []


def test_process_batch_should_store_pdf_and_publish_report_ready_when_report_requested(
    deps: Dependencies, database: FakeDatabase, s3: FakeS3, sns: FakeSns
) -> None:
    database.connection = FakeConnection(rows=[(new_id(), "Tea", Decimal("3"), Decimal("30.50"))])
    payload = report_payload()

    result = process_batch({"Records": [record(envelope_body("ReportRequested", payload))]}, deps)

    assert result == {"batchItemFailures": []}
    assert s3.put_calls[0]["Key"] == f"reports/{payload['requestId']}.pdf"
    assert s3.put_calls[0]["Body"].startswith(b"%PDF")
    [call] = sns.publish_calls
    published = json.loads(call["Message"])["payload"]
    assert published["requestId"] == payload["requestId"]
    assert published["clientId"] == payload["clientId"]
    assert published["reportType"] == "sales-by-product"
    assert published["downloadUrl"]
    assert published["expiresAt"] == "2026-12-07T10:15:30Z"
    assert database.connection.cursor_instance.executed[0][1][0] == payload["clientId"]


def test_process_batch_should_drop_unknown_report_type_and_report_success(
    deps: Dependencies, s3: FakeS3, sns: FakeSns
) -> None:
    body = envelope_body("ReportRequested", report_payload(reportType="inventory"))

    result = process_batch({"Records": [record(body)]}, deps)

    assert result == {"batchItemFailures": []}
    assert s3.put_calls == []
    assert sns.publish_calls == []


def test_process_batch_should_report_success_when_event_type_unknown(deps: Dependencies) -> None:
    result = process_batch({"Records": [record(envelope_body("OrderRejected", {}))]}, deps)

    assert result == {"batchItemFailures": []}


@pytest.mark.parametrize(
    "body",
    [
        "{broken",
        "[]",
        json.dumps({"eventType": "ProductChanged"}),
        envelope_body("ProductChanged", product_payload(productVersion="3")),
        envelope_body("ProductChanged", product_payload(), version=2),
        envelope_body("OrderAccepted", order_payload(lines=[line_payload(unitPrice=10.5)])),
        envelope_body("OrderAccepted", order_payload(), version=2),
        envelope_body("ReportRequested", report_payload(**{"from": "2026-11-1"})),
        envelope_body("ReportRequested", report_payload(**{"from": "2026-12-01", "to": "2026-11-01"})),
        envelope_body("ReportRequested", report_payload(), version=3),
        None,
    ],
)
def test_process_batch_should_report_record_as_failure_when_body_is_invalid(deps: Dependencies, body) -> None:
    bad = record(body)

    result = process_batch({"Records": [bad]}, deps)

    assert failed_ids(result) == [bad["messageId"]]


def test_process_batch_should_list_only_failed_records_when_batch_is_mixed(
    deps: Dependencies, repository: FakeRepository
) -> None:
    first = record(envelope_body("ProductChanged", product_payload()))
    broken = record("{broken")
    second = record(envelope_body("OrderAccepted", order_payload()))
    unknown = record(envelope_body("Nothing", {}))
    invalid_order = record(envelope_body("OrderAccepted", order_payload(lines=[line_payload(quantity=1)])))

    result = process_batch({"Records": [first, broken, second, unknown, invalid_order]}, deps)

    assert failed_ids(result) == [broken["messageId"], invalid_order["messageId"]]
    assert len(repository.products) == 1
    assert len(repository.orders) == 1


def test_process_batch_should_continue_with_later_records_when_repository_raises(
    deps: Dependencies, repository: FakeRepository
) -> None:
    def explode(product_id: str, name: str, product_version: int) -> bool:
        raise ConnectionError("db down")

    repository.upsert_product = explode
    failing = record(envelope_body("ProductChanged", product_payload()))
    healthy = record(envelope_body("OrderAccepted", order_payload()))

    result = process_batch({"Records": [failing, healthy]}, deps)

    assert failed_ids(result) == [failing["messageId"]]
    assert len(repository.orders) == 1


def test_process_batch_should_report_failure_when_publishing_fails(deps: Dependencies, sns: FakeSns) -> None:
    def explode(**kwargs) -> None:
        raise ConnectionError("sns down")

    sns.publish = explode
    rec = record(envelope_body("ReportRequested", report_payload()))

    result = process_batch({"Records": [rec]}, deps)

    assert failed_ids(result) == [rec["messageId"]]


def test_process_batch_should_check_connection_health_before_batch_and_after_each_failure(
    deps: Dependencies, database: FakeDatabase
) -> None:
    records = [record("{a"), record("{b"), record(envelope_body("ProductChanged", product_payload()))]

    process_batch({"Records": records}, deps)

    assert database.discard_calls == 1 + 2


def test_process_batch_should_not_touch_database_when_no_records(deps: Dependencies, database: FakeDatabase) -> None:
    process_batch({"Records": []}, deps)

    assert database.discard_calls == 0


def test_process_batch_should_log_batch_totals(deps: Dependencies, caplog: pytest.LogCaptureFixture) -> None:
    process_batch({"Records": [record("{x"), record(envelope_body("ProductChanged", product_payload()))]}, deps)

    summary = next(r for r in caplog.records if getattr(r, "event", None) == "BATCH_PROCESSED")
    assert summary.fields == {"total": 2, "failed": 1}
