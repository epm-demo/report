import pytest
from unit_support import (
    FakeDatabase,
    FakePublisher,
    FakeRepository,
    FakeStorage,
    envelope_body,
    order_payload,
    product_payload,
    record,
)

from report.handler import Dependencies, process_batch


@pytest.fixture
def deps(repository: FakeRepository, database: FakeDatabase, fixed_clock) -> Dependencies:
    return Dependencies(
        database=database,
        repository=repository,
        storage=FakeStorage(),
        publisher=FakePublisher(),
        clock=fixed_clock,
    )


@pytest.fixture
def failing_product_upsert(repository: FakeRepository) -> None:
    def fail(product_id: str, name: str, product_version: int) -> bool:
        raise ConnectionError("db down")

    repository.upsert_product = fail


def failed_ids(result: dict) -> list[str]:
    return [item["itemIdentifier"] for item in result["batchItemFailures"]]


def logged_events(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [str(entry.event) for entry in caplog.records if hasattr(entry, "event")]


@pytest.mark.usefixtures("failing_product_upsert")
def test_process_batch_should_report_only_failed_records_when_batch_is_mixed(
    deps: Dependencies, repository: FakeRepository
) -> None:
    stored = record(envelope_body("OrderAccepted", order_payload()))
    malformed = record("{broken")
    failing = record(envelope_body("ProductChanged", product_payload()))
    unknown_type = record(envelope_body("OrderRejected", {}))
    stored_after_failures = record(envelope_body("OrderAccepted", order_payload()))

    result = process_batch({"Records": [stored, malformed, failing, unknown_type, stored_after_failures]}, deps)

    assert failed_ids(result) == [malformed["messageId"], failing["messageId"]]
    assert len(repository.orders) == 2


@pytest.mark.usefixtures("failing_product_upsert")
@pytest.mark.parametrize(
    ("body", "expected_event"),
    [
        pytest.param("{broken", "EVENT_UNPROCESSABLE", id="malformed body"),
        pytest.param(
            envelope_body("ProductChanged", product_payload(), version=2),
            "EVENT_UNPROCESSABLE",
            id="unsupported version",
        ),
        pytest.param(envelope_body("ProductChanged", product_payload()), "EVENT_FAILED", id="unexpected error"),
    ],
)
def test_process_batch_should_log_failure_by_cause_when_record_fails(
    deps: Dependencies, caplog: pytest.LogCaptureFixture, body: str, expected_event: str
) -> None:
    process_batch({"Records": [record(body)]}, deps)

    failures = [event for event in logged_events(caplog) if event in {"EVENT_UNPROCESSABLE", "EVENT_FAILED"}]
    assert failures == [expected_event]


def test_process_batch_should_log_reason_when_record_is_unprocessable(
    deps: Dependencies, caplog: pytest.LogCaptureFixture
) -> None:
    process_batch({"Records": [record("[]")]}, deps)

    [entry] = [entry for entry in caplog.records if getattr(entry, "event", None) == "EVENT_UNPROCESSABLE"]
    assert entry.fields["reason"] == "envelope must be an object"


def test_process_batch_should_check_connection_health_before_batch_and_after_each_failure_when_records_fail(
    deps: Dependencies, database: FakeDatabase
) -> None:
    records = [record("{a"), record("{b"), record(envelope_body("ProductChanged", product_payload()))]

    process_batch({"Records": records}, deps)

    assert database.discard_calls == 1 + 2
