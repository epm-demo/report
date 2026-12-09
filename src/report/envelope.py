import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from report.orders import OrderLine

PRODUCT_CHANGED = "ProductChanged"
ORDER_ACCEPTED = "OrderAccepted"
REPORT_REQUESTED = "ReportRequested"

ISO_DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

SUPPORTED_VERSIONS: dict[str, int] = {PRODUCT_CHANGED: 1, ORDER_ACCEPTED: 1, REPORT_REQUESTED: 1}


class MalformedEventError(ValueError):
    pass


@dataclass(frozen=True)
class Envelope:
    event_id: UUID
    event_type: str
    version: int
    occurred_at: datetime
    payload: dict[str, Any]


@dataclass(frozen=True)
class ProductChangedPayload:
    product_id: str
    name: str
    product_version: int


@dataclass(frozen=True)
class OrderAcceptedPayload:
    order_id: str
    client_id: str
    lines: tuple[OrderLine, ...]


@dataclass(frozen=True)
class ReportRequestedPayload:
    request_id: str
    client_id: str
    report_type: str
    period_from: date
    period_to: date


def parse_envelope(body: Any) -> Envelope:
    if not isinstance(body, str):
        raise MalformedEventError("message body must be a string")
    try:
        document = json.loads(body)
    except json.JSONDecodeError as error:
        raise MalformedEventError(f"message body is not valid JSON: {error}") from error
    fields = _require_object(document, "envelope")
    event_type = _text(fields, "eventType")
    version = _integer(fields, "version")
    _require_supported_version(event_type, version)
    return Envelope(
        event_id=_uuid(fields, "eventId"),
        event_type=event_type,
        version=version,
        occurred_at=_instant(fields, "occurredAt"),
        payload=_require_object(fields.get("payload"), "payload"),
    )


def parse_product_changed(payload: dict[str, Any]) -> ProductChangedPayload:
    return ProductChangedPayload(
        product_id=str(_uuid(payload, "productId")),
        name=_text(payload, "name"),
        product_version=_integer(payload, "productVersion"),
    )


def parse_order_accepted(payload: dict[str, Any]) -> OrderAcceptedPayload:
    raw_lines = payload.get("lines")
    if not isinstance(raw_lines, list):
        raise MalformedEventError("lines must be an array")
    return OrderAcceptedPayload(
        order_id=str(_uuid(payload, "orderId")),
        client_id=str(_uuid(payload, "clientId")),
        lines=tuple(_parse_order_line(_require_object(raw, "line")) for raw in raw_lines),
    )


def parse_report_requested(payload: dict[str, Any]) -> ReportRequestedPayload:
    period_from = _date(payload, "from")
    period_to = _date(payload, "to")
    if period_from > period_to:
        raise MalformedEventError(f"from {period_from} is after to {period_to}")
    return ReportRequestedPayload(
        request_id=str(_uuid(payload, "requestId")),
        client_id=str(_uuid(payload, "clientId")),
        report_type=_text(payload, "reportType"),
        period_from=period_from,
        period_to=period_to,
    )


def _parse_order_line(line: dict[str, Any]) -> OrderLine:
    return OrderLine(
        product_id=str(_uuid(line, "productId")),
        unit_name=_optional_text(line, "unitName"),
        coefficient=_decimal(line, "coefficient"),
        quantity=_decimal(line, "quantity"),
        unit_price=_decimal(line, "unitPrice"),
    )


def _require_supported_version(event_type: str, version: int) -> None:
    supported = SUPPORTED_VERSIONS.get(event_type)
    if supported is not None and version != supported:
        raise MalformedEventError(f"{event_type} version {version} is not supported, expected {supported}")


def _require_object(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MalformedEventError(f"{name} must be an object")
    return value


def _text(fields: dict[str, Any], name: str) -> str:
    value = fields.get(name)
    if not isinstance(value, str) or not value.strip():
        raise MalformedEventError(f"{name} must be a non-empty string")
    return value


def _optional_text(fields: dict[str, Any], name: str) -> str | None:
    if fields.get(name) is None:
        return None
    return _text(fields, name)


def _integer(fields: dict[str, Any], name: str) -> int:
    value = fields.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise MalformedEventError(f"{name} must be an integer")
    return value


def _uuid(fields: dict[str, Any], name: str) -> UUID:
    text = _text(fields, name)
    try:
        return UUID(text)
    except ValueError as error:
        raise MalformedEventError(f"{name} must be a UUID") from error


def _decimal(fields: dict[str, Any], name: str) -> Decimal:
    value = fields.get(name)
    if not isinstance(value, str):
        raise MalformedEventError(f"{name} must be a decimal string")
    try:
        parsed = Decimal(str(value).strip())
    except InvalidOperation as error:
        raise MalformedEventError(f"{name} must be a decimal") from error
    if not parsed.is_finite():
        raise MalformedEventError(f"{name} must be a finite decimal")
    return parsed


def _date(fields: dict[str, Any], name: str) -> date:
    text = _text(fields, name)
    if ISO_DATE_PATTERN.fullmatch(text) is None:
        raise MalformedEventError(f"{name} must match YYYY-MM-DD")
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise MalformedEventError(f"{name} must be a valid calendar date") from error


def _instant(fields: dict[str, Any], name: str) -> datetime:
    text = _text(fields, name)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as error:
        raise MalformedEventError(f"{name} must be an ISO-8601 instant") from error
    if parsed.tzinfo is None:
        raise MalformedEventError(f"{name} must carry a UTC offset")
    return parsed.astimezone(UTC)
