import json
import logging
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from report.clock import require_utc, utc_now
from report.log_events import LogEvent
from report.logging_setup import log_extra
from report.tracing import TRACEPARENT_ATTRIBUTE, current_trace, outgoing_traceparent

logger = logging.getLogger(__name__)

REPORT_READY = "ReportReady"
REPORT_READY_VERSION = 1
EVENT_TYPE_ATTRIBUTE = "eventType"
REPORT_READY_EVENT_NAMESPACE = uuid.UUID("58be114d-1de4-4ffb-825f-c829ca8cefad")


class TopicNotFoundError(LookupError):
    def __init__(self, topic_name: str) -> None:
        super().__init__(f"SNS topic {topic_name!r} was not found")
        self.topic_name = topic_name


def resolve_topic_arn(sns_client: Any, topic_name: str) -> str:
    suffix = f":{topic_name}"
    for page in sns_client.get_paginator("list_topics").paginate():
        for topic in page["Topics"]:
            if topic["TopicArn"].endswith(suffix):
                return topic["TopicArn"]
    raise TopicNotFoundError(topic_name)


def format_instant(instant: datetime) -> str:
    return require_utc(instant, "instant").strftime("%Y-%m-%dT%H:%M:%SZ")


def report_ready_event_id(request_id: str) -> uuid.UUID:
    return uuid.uuid5(REPORT_READY_EVENT_NAMESPACE, request_id)


def build_report_ready_envelope(
    event_id: uuid.UUID,
    occurred_at: datetime,
    request_id: str,
    client_id: str,
    report_type: str,
    download_url: str,
    expires_at: datetime,
) -> dict[str, Any]:
    return {
        "eventId": str(event_id),
        "eventType": REPORT_READY,
        "version": REPORT_READY_VERSION,
        "occurredAt": format_instant(occurred_at),
        "payload": {
            "requestId": request_id,
            "clientId": client_id,
            "reportType": report_type,
            "downloadUrl": download_url,
            "expiresAt": format_instant(expires_at),
        },
    }


def _message_attributes() -> dict[str, dict[str, str]]:
    attributes = {EVENT_TYPE_ATTRIBUTE: {"DataType": "String", "StringValue": REPORT_READY}}
    trace = current_trace.get()
    if trace is not None:
        attributes[TRACEPARENT_ATTRIBUTE] = {"DataType": "String", "StringValue": outgoing_traceparent(trace)}
    return attributes


class ReportReadyPublisher:
    def __init__(
        self,
        sns_client: Any,
        topic_name: str,
        topic_arn: str | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._sns_client = sns_client
        self._topic_name = topic_name
        self._topic_arn = topic_arn
        self._clock = clock

    def publish(
        self,
        request_id: str,
        client_id: str,
        report_type: str,
        download_url: str,
        expires_at: datetime,
    ) -> None:
        envelope = build_report_ready_envelope(
            report_ready_event_id(request_id),
            self._clock(),
            request_id,
            client_id,
            report_type,
            download_url,
            expires_at,
        )
        self._sns_client.publish(
            TopicArn=self._resolve_topic_arn(),
            Message=json.dumps(envelope),
            MessageAttributes=_message_attributes(),
        )
        logger.info(
            "ReportReady published",
            extra=log_extra(LogEvent.REPORT_READY_PUBLISHED, requestId=request_id, eventId=envelope["eventId"]),
        )

    def _resolve_topic_arn(self) -> str:
        if self._topic_arn is None:
            self._topic_arn = resolve_topic_arn(self._sns_client, self._topic_name)
        return self._topic_arn
