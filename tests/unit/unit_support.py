import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from report.orders import OrderLine
from report.storage import StoredReport

FIXED_NOW = datetime(2026, 12, 7, 9, 15, 30, tzinfo=UTC)
OCCURRED_AT_TEXT = "2026-12-07T09:15:30Z"
PRESIGNED_URL = "https://files.example.test/report.pdf?signature=abc"


def new_id() -> str:
    return str(uuid.uuid4())


def envelope_dict(
    event_type: str, payload: dict[str, Any], version: int = 1, occurred_at: str = OCCURRED_AT_TEXT
) -> dict[str, Any]:
    return {
        "eventId": new_id(),
        "eventType": event_type,
        "version": version,
        "occurredAt": occurred_at,
        "payload": payload,
    }


def envelope_body(event_type: str, payload: dict[str, Any], version: int = 1) -> str:
    return json.dumps(envelope_dict(event_type, payload, version))


def product_payload(**overrides: Any) -> dict[str, Any]:
    return {"productId": new_id(), "name": "Sunflower oil", "productVersion": 3, **overrides}


def line_payload(**overrides: Any) -> dict[str, Any]:
    return {
        "productId": new_id(),
        "unitName": "box",
        "coefficient": "12",
        "quantity": "2",
        "unitPrice": "10200.00",
        **overrides,
    }


def order_payload(**overrides: Any) -> dict[str, Any]:
    return {"orderId": new_id(), "clientId": new_id(), "lines": [line_payload()], **overrides}


def report_payload(**overrides: Any) -> dict[str, Any]:
    return {
        "requestId": new_id(),
        "clientId": new_id(),
        "reportType": "sales-by-product",
        "from": "2026-11-01",
        "to": "2026-11-30",
        **overrides,
    }


def record(body: str, message_id: str | None = None) -> dict[str, Any]:
    return {"messageId": message_id or new_id(), "body": body}


class FakeRepository:
    def __init__(self, applied: bool = True) -> None:
        self.applied = applied
        self.products: list[tuple[str, str, int]] = []
        self.orders: list[tuple[str, str, datetime, Sequence[OrderLine]]] = []

    def upsert_product(self, product_id: str, name: str, product_version: int) -> bool:
        self.products.append((product_id, name, product_version))
        return self.applied

    def insert_accepted_order(
        self, order_id: str, client_id: str, sold_at: datetime, lines: Sequence[OrderLine]
    ) -> bool:
        self.orders.append((order_id, client_id, sold_at, lines))
        return self.applied


class FakeStorage:
    def __init__(self) -> None:
        self.stored: list[tuple[str, bytes]] = []

    def store(self, request_id: str, pdf: bytes) -> StoredReport:
        self.stored.append((request_id, pdf))
        return StoredReport(
            key=f"reports/{request_id}.pdf", download_url=PRESIGNED_URL, expires_at=FIXED_NOW.replace(hour=10)
        )


class FakePublisher:
    def __init__(self) -> None:
        self.published: list[tuple[str, str, str, str, datetime]] = []

    def publish(
        self, request_id: str, client_id: str, report_type: str, download_url: str, expires_at: datetime
    ) -> None:
        self.published.append((request_id, client_id, report_type, download_url, expires_at))


class FakeS3:
    def __init__(self) -> None:
        self.put_calls: list[dict[str, Any]] = []
        self.presign_calls: list[tuple[str, dict[str, Any], int]] = []

    def put_object(self, **kwargs: Any) -> None:
        self.put_calls.append(kwargs)

    def generate_presigned_url(self, operation: str, Params: dict[str, Any], ExpiresIn: int) -> str:  # noqa: N803
        self.presign_calls.append((operation, Params, ExpiresIn))
        return PRESIGNED_URL


class FakeSns:
    def __init__(self, topic_arns: Sequence[Sequence[str]] = ()) -> None:
        self.pages = [{"Topics": [{"TopicArn": arn} for arn in page]} for page in topic_arns]
        self.publish_calls: list[dict[str, Any]] = []

    def get_paginator(self, name: str) -> "FakeSns":
        assert name == "list_topics"
        return self

    def paginate(self) -> list[dict[str, Any]]:
        return self.pages

    def publish(self, **kwargs: Any) -> None:
        self.publish_calls.append(kwargs)


class FakeCursor:
    def __init__(self, rowcounts: Sequence[int], rows: Sequence[tuple[Any, ...]]) -> None:
        self._rowcounts = list(rowcounts)
        self._rows = list(rows)
        self.rowcount = -1
        self.executed: list[tuple[str, tuple[Any, ...]]] = []
        self.closed = False

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self.executed.append((sql, params))
        if self._rowcounts:
            self.rowcount = self._rowcounts.pop(0)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def close(self) -> None:
        self.closed = True


class FakeConnection:
    def __init__(self, rowcounts: Sequence[int] = (), rows: Sequence[tuple[Any, ...]] = ()) -> None:
        self.cursor_instance = FakeCursor(rowcounts, rows)
        self.commits = 0
        self.rollbacks = 0

    def cursor(self) -> FakeCursor:
        return self.cursor_instance

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


class FakeDatabase:
    def __init__(self, connection: FakeConnection | None = None) -> None:
        self.connection = connection or FakeConnection()
        self.discard_calls = 0

    def __call__(self) -> FakeConnection:
        return self.connection

    def discard_if_broken(self) -> None:
        self.discard_calls += 1


def order_line(**overrides: Any) -> OrderLine:
    values: dict[str, Any] = {
        "product_id": new_id(),
        "unit_name": "box",
        "coefficient": Decimal(12),
        "quantity": Decimal(2),
        "unit_price": Decimal("10200.00"),
    }
    return OrderLine(**{**values, **overrides})
