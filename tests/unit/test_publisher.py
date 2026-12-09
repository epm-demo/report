import json
import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest
from unit_support import FIXED_NOW, FakeSns, new_id

from report.clock import NaiveDatetimeError
from report.publisher import (
    ReportReadyPublisher,
    TopicNotFoundError,
    build_report_ready_envelope,
    format_instant,
    resolve_topic_arn,
)

EXPIRES_AT = datetime(2026, 12, 8, 9, 15, 30, tzinfo=UTC)


def make_publisher(sns: FakeSns, topic_arn: str | None = "arn:test:events") -> ReportReadyPublisher:
    return ReportReadyPublisher(sns, "events", topic_arn, clock=lambda: FIXED_NOW)


def publish_default(publisher: ReportReadyPublisher, request_id: str = "req-1", client_id: str = "client-1") -> None:
    publisher.publish(request_id, client_id, "sales-by-product", "https://files.example.test/x.pdf", EXPIRES_AT)


def test_format_instant_should_render_utc_instant_with_z_suffix() -> None:
    assert format_instant(datetime(2026, 12, 7, 9, 15, 30, 999999, tzinfo=UTC)) == "2026-12-07T09:15:30Z"


def test_format_instant_should_convert_offset_to_utc() -> None:
    assert (
        format_instant(datetime(2026, 12, 7, 14, 15, 30, tzinfo=timezone(timedelta(hours=5)))) == "2026-12-07T09:15:30Z"
    )


def test_format_instant_should_raise_when_naive() -> None:
    with pytest.raises(NaiveDatetimeError):
        format_instant(datetime(2026, 12, 7, 9, 15, 30))


def test_build_report_ready_envelope_should_follow_event_contract() -> None:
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


def test_publish_should_send_envelope_as_message_to_topic(sns: FakeSns) -> None:
    request_id, client_id = new_id(), new_id()

    publish_default(make_publisher(sns), request_id, client_id)

    [call] = sns.publish_calls
    assert call["TopicArn"] == "arn:test:events"
    message = json.loads(call["Message"])
    assert message["eventType"] == "ReportReady"
    assert message["version"] == 1
    assert message["occurredAt"] == "2026-12-07T09:15:30Z"
    assert message["payload"]["requestId"] == request_id
    assert message["payload"]["clientId"] == client_id
    assert message["payload"]["expiresAt"] == "2026-12-08T09:15:30Z"
    assert uuid.UUID(message["eventId"])


def test_publish_should_set_event_type_message_attribute(sns: FakeSns) -> None:
    publish_default(make_publisher(sns))

    assert sns.publish_calls[0]["MessageAttributes"] == {
        "eventType": {"DataType": "String", "StringValue": "ReportReady"}
    }


def test_publish_should_use_new_event_id_for_each_publication(sns: FakeSns) -> None:
    publisher = make_publisher(sns)

    publish_default(publisher)
    publish_default(publisher)

    ids = {json.loads(call["Message"])["eventId"] for call in sns.publish_calls}
    assert len(ids) == 2


def test_publish_should_resolve_topic_arn_by_name_once_when_arn_not_configured() -> None:
    sns = FakeSns(topic_arns=[["arn:aws:sns:r:1:other"], ["arn:aws:sns:r:1:events"]])
    publisher = make_publisher(sns, topic_arn=None)

    publish_default(publisher)
    sns.pages = []
    publish_default(publisher)

    assert [call["TopicArn"] for call in sns.publish_calls] == ["arn:aws:sns:r:1:events"] * 2


def test_resolve_topic_arn_should_not_match_topic_with_longer_name() -> None:
    sns = FakeSns(topic_arns=[["arn:aws:sns:r:1:my-events", "arn:aws:sns:r:1:events"]])

    assert resolve_topic_arn(sns, "events") == "arn:aws:sns:r:1:events"


def test_resolve_topic_arn_should_raise_when_topic_is_missing() -> None:
    with pytest.raises(TopicNotFoundError, match="events"):
        resolve_topic_arn(FakeSns(topic_arns=[["arn:aws:sns:r:1:other"]]), "events")


def test_publish_should_not_publish_when_topic_cannot_be_resolved() -> None:
    sns = FakeSns(topic_arns=[[]])

    with pytest.raises(TopicNotFoundError):
        publish_default(make_publisher(sns, topic_arn=None))

    assert sns.publish_calls == []
