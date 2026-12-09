import json
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import pg8000.dbapi

EVENT_VERSION = 1
SALES_BY_PRODUCT = "sales-by-product"
BASE_UNIT = "piece"
REPORT_READY = "ReportReady"
POLL_WAIT_SECONDS = 1

type Deliver = Callable[..., dict[str, list[dict[str, str]]]]


def new_id() -> str:
    return str(uuid.uuid4())


def envelope(event_type: str, payload: dict[str, Any], occurred_at: str) -> dict[str, Any]:
    return {
        "eventId": new_id(),
        "eventType": event_type,
        "version": EVENT_VERSION,
        "occurredAt": occurred_at,
        "payload": payload,
    }


def product_changed(
    product_id: str, name: str, product_version: int, occurred_at: str = "2026-11-01T08:00:00Z"
) -> dict[str, Any]:
    payload = {
        "productId": product_id,
        "externalId": f"SKU-{product_id[:8]}",
        "name": name,
        "active": True,
        "productVersion": product_version,
        "units": [{"unitId": new_id(), "name": BASE_UNIT, "coefficient": "1", "base": True}],
        "prices": [{"priceTypeId": new_id(), "price": "100.00"}],
    }
    return envelope("ProductChanged", payload, occurred_at)


def order_line(
    product_id: str, quantity: str, unit_price: str, coefficient: str = "1", unit_name: str = BASE_UNIT
) -> dict[str, Any]:
    return {
        "productId": product_id,
        "unitName": unit_name,
        "coefficient": coefficient,
        "quantity": quantity,
        "unitPrice": unit_price,
    }


def order_accepted(order_id: str, client_id: str, lines: Sequence[dict[str, Any]], occurred_at: str) -> dict[str, Any]:
    payload = {
        "orderId": order_id,
        "sourceOrderId": f"SF-{order_id[:8]}",
        "clientId": client_id,
        "currency": "KZT",
        "lines": list(lines),
    }
    return envelope("OrderAccepted", payload, occurred_at)


def report_requested(
    request_id: str, client_id: str, period_from: str, period_to: str, report_type: str = SALES_BY_PRODUCT
) -> dict[str, Any]:
    payload = {
        "requestId": request_id,
        "clientId": client_id,
        "reportType": report_type,
        "from": period_from,
        "to": period_to,
    }
    return envelope("ReportRequested", payload, "2026-12-09T10:00:00Z")


def sqs_record(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "messageId": new_id(),
        "receiptHandle": new_id(),
        "body": json.dumps(event),
        "attributes": {"ApproximateReceiveCount": "1"},
        "messageAttributes": {
            "eventType": {
                "stringValue": event["eventType"],
                "stringListValues": [],
                "binaryListValues": [],
                "dataType": "String",
            }
        },
        "eventSource": "aws:sqs",
    }


def sqs_event(*events: dict[str, Any]) -> dict[str, Any]:
    return {"Records": [sqs_record(event) for event in events]}


def execute(connection: pg8000.dbapi.Connection, sql: str, params: Sequence[Any] = ()) -> None:
    cursor = connection.cursor()
    try:
        cursor.execute(sql, tuple(params))
    finally:
        cursor.close()


def fetch_all(connection: pg8000.dbapi.Connection, sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
    cursor = connection.cursor()
    try:
        cursor.execute(sql, tuple(params))
        return [tuple(row) for row in cursor.fetchall()]
    finally:
        cursor.close()


@dataclass(frozen=True)
class ReceivedEvent:
    envelope: dict[str, Any]
    event_type_attribute: str | None


class ReportReadyInbox:
    def __init__(self, sqs_client: Any, queue_url: str) -> None:
        self._sqs = sqs_client
        self._queue_url = queue_url

    def collect(self, request_id: str, timeout_seconds: float) -> list[ReceivedEvent]:
        matching: list[ReceivedEvent] = []
        deadline = time.monotonic() + timeout_seconds
        while not matching and time.monotonic() < deadline:
            matching.extend(event for event in self._drain() if event.envelope["payload"]["requestId"] == request_id)
        return matching

    def _drain(self) -> list[ReceivedEvent]:
        response = self._sqs.receive_message(
            QueueUrl=self._queue_url,
            MaxNumberOfMessages=10,
            WaitTimeSeconds=POLL_WAIT_SECONDS,
            MessageAttributeNames=["All"],
        )
        received = []
        for message in response.get("Messages", []):
            self._sqs.delete_message(QueueUrl=self._queue_url, ReceiptHandle=message["ReceiptHandle"])
            attribute = message.get("MessageAttributes", {}).get("eventType", {})
            received.append(ReceivedEvent(json.loads(message["Body"]), attribute.get("StringValue")))
        return received
