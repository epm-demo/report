import json
import re
import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest
from unit_support import FIXED_NOW, FakeSns, record

from report.clock import NaiveDatetimeError
from report.publisher import (
    ReportReadyPublisher,
    TopicNotFoundError,
    build_report_ready_envelope,
    format_instant,
    report_ready_event_id,
    resolve_topic_arn,
)
from report.tracing import trace_scope

EXPIRES_AT = datetime(2026, 12, 8, 9, 15, 30, tzinfo=UTC)


def make_publisher(sns: FakeSns, topic_arn: str | None = "arn:test:events") -> ReportReadyPublisher:
    return ReportReadyPublisher(sns, "events", topic_arn, clock=lambda: FIXED_NOW)


def publish_default(publisher: ReportReadyPublisher) -> None:
    publisher.publish("req-1", "client-1", "sales-by-product", "https://files.example.test/x.pdf", EXPIRES_AT)


@pytest.mark.parametrize(
    "instant",
    [
        pytest.param(datetime(2026, 12, 7, 9, 15, 30, 999999, tzinfo=UTC), id="UTC with microseconds"),
        pytest.param(datetime(2026, 12, 7, 14, 15, 30, tzinfo=timezone(timedelta(hours=5))), id="offset +05:00"),
    ],
)
def test_format_instant_should_render_utc_seconds_with_z_suffix_when_instant_is_aware(instant: datetime) -> None:
    assert format_instant(instant) == "2026-12-07T09:15:30Z"


def test_format_instant_should_raise_when_instant_is_naive() -> None:
    with pytest.raises(NaiveDatetimeError):
        format_instant(datetime(2026, 12, 7, 9, 15, 30))


def test_build_report_ready_envelope_should_follow_event_contract_when_fields_are_given() -> None:
    event_id = uuid.uuid4()

    envelope = build_report_ready_envelope(
        event_id, FIXED_NOW, "req-1", "client-1", "sales-by-product", "https://files.example.test/x.pdf", EXPIRES_AT
    )

    assert envelope == {
        "eventId": str(event_id),
        "eventType": "ReportReady",
        "version": 1,
        "occurredAt": "2026-12-07T09:15:30Z",
        "payload": {
            "requestId": "req-1",
            "clientId": "client-1",
            "reportType": "sales-by-product",
            "downloadUrl": "https://files.example.test/x.pdf",
            "expiresAt": "2026-12-08T09:15:30Z",
        },
    }


def test_publish_should_reuse_event_id_when_same_request_is_published_again(sns: FakeSns) -> None:
    publisher = make_publisher(sns)

    publish_default(publisher)
    publish_default(publisher)

    ids = {json.loads(call["Message"])["eventId"] for call in sns.publish_calls}
    assert len(ids) == 1


def test_report_ready_event_id_should_be_deterministic_when_request_id_is_same() -> None:
    assert report_ready_event_id("req-1") == report_ready_event_id("req-1")


def test_report_ready_event_id_should_differ_when_request_ids_differ() -> None:
    assert report_ready_event_id("req-1") != report_ready_event_id("req-2")


def test_publish_should_resolve_topic_arn_by_name_once_when_arn_not_configured() -> None:
    sns = FakeSns(topic_arns=[["arn:aws:sns:r:1:other"], ["arn:aws:sns:r:1:events"]])
    publisher = make_publisher(sns, topic_arn=None)

    publish_default(publisher)
    sns.pages = []
    publish_default(publisher)

    assert [call["TopicArn"] for call in sns.publish_calls] == ["arn:aws:sns:r:1:events"] * 2


def test_resolve_topic_arn_should_match_exact_name_when_longer_name_shares_suffix() -> None:
    sns = FakeSns(topic_arns=[["arn:aws:sns:r:1:my-events", "arn:aws:sns:r:1:events"]])

    assert resolve_topic_arn(sns, "events") == "arn:aws:sns:r:1:events"


def test_resolve_topic_arn_should_raise_when_topic_is_missing() -> None:
    with pytest.raises(TopicNotFoundError, match="events"):
        resolve_topic_arn(FakeSns(topic_arns=[["arn:aws:sns:r:1:other"]]), "events")


def test_publish_should_send_traceparent_with_same_trace_id_when_trace_active(sns: FakeSns) -> None:
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    publisher = make_publisher(sns)

    with trace_scope(record("{}", f"00-{trace_id}-00f067aa0ba902b7-00")):
        publish_default(publisher)

    attributes = sns.publish_calls[0]["MessageAttributes"]
    assert attributes["eventType"] == {"DataType": "String", "StringValue": "ReportReady"}
    assert attributes["traceparent"]["DataType"] == "String"
    assert re.fullmatch(
        rf"00-{trace_id}-(?!00f067aa0ba902b7)[0-9a-f]{{16}}-00", attributes["traceparent"]["StringValue"]
    )


def test_publish_should_send_traceparent_with_default_flags_when_trace_was_generated(sns: FakeSns) -> None:
    publisher = make_publisher(sns)

    with trace_scope(record("{}")):
        publish_default(publisher)

    value = sns.publish_calls[0]["MessageAttributes"]["traceparent"]["StringValue"]
    assert re.fullmatch(r"00-[0-9a-f]{32}-[0-9a-f]{16}-01", value)


def test_publish_should_omit_traceparent_when_no_trace_active(sns: FakeSns) -> None:
    publish_default(make_publisher(sns))

    assert set(sns.publish_calls[0]["MessageAttributes"]) == {"eventType"}
