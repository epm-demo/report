import json
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from unit_support import (
    envelope_body,
    envelope_dict,
    line_payload,
    new_id,
    order_payload,
    product_payload,
    report_payload,
)

from report.envelope import (
    MalformedEventError,
    parse_envelope,
    parse_order_accepted,
    parse_product_changed,
    parse_report_requested,
)


def test_parse_envelope_should_return_envelope_when_body_is_valid() -> None:
    document = envelope_dict("ProductChanged", {"k": "v"})

    envelope = parse_envelope(json.dumps(document))

    assert str(envelope.event_id) == document["eventId"]
    assert envelope.event_type == "ProductChanged"
    assert envelope.version == 1
    assert envelope.occurred_at == datetime(2026, 12, 7, 9, 15, 30, tzinfo=UTC)
    assert envelope.payload == {"k": "v"}


def test_parse_envelope_should_normalise_occurred_at_to_utc_when_offset_given() -> None:
    document = envelope_dict("ProductChanged", {}, occurred_at="2026-12-07T14:15:30+05:00")

    envelope = parse_envelope(json.dumps(document))

    assert envelope.occurred_at == datetime(2026, 12, 7, 9, 15, 30, tzinfo=UTC)
    assert envelope.occurred_at.utcoffset().total_seconds() == 0


def test_parse_envelope_should_accept_unknown_event_type_with_any_version() -> None:
    document = envelope_dict("SomethingNew", {}, version=9)

    envelope = parse_envelope(json.dumps(document))

    assert envelope.event_type == "SomethingNew"
    assert envelope.version == 9


@pytest.mark.parametrize("body", [None, 42, b"{}", {"eventType": "x"}])
def test_parse_envelope_should_raise_when_body_is_not_a_string(body) -> None:
    with pytest.raises(MalformedEventError, match="must be a string"):
        parse_envelope(body)


@pytest.mark.parametrize("body", ["", "{not json", "<xml/>"])
def test_parse_envelope_should_raise_when_body_is_not_json(body: str) -> None:
    with pytest.raises(MalformedEventError, match="not valid JSON"):
        parse_envelope(body)


@pytest.mark.parametrize("body", ["[]", '"text"', "7", "null"])
def test_parse_envelope_should_raise_when_document_is_not_an_object(body: str) -> None:
    with pytest.raises(MalformedEventError, match="envelope must be an object"):
        parse_envelope(body)


@pytest.mark.parametrize("field", ["eventId", "eventType", "version", "occurredAt", "payload"])
def test_parse_envelope_should_raise_when_field_is_missing(field: str) -> None:
    document = envelope_dict("ProductChanged", {})
    del document[field]

    with pytest.raises(MalformedEventError):
        parse_envelope(json.dumps(document))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("eventId", 5),
        ("eventId", "not-a-uuid"),
        ("eventType", ""),
        ("eventType", "  "),
        ("eventType", 7),
        ("version", "1"),
        ("version", 1.0),
        ("version", True),
        ("occurredAt", "2026-12-07T09:15:30"),
        ("occurredAt", "yesterday"),
        ("occurredAt", 1700000000),
        ("payload", []),
        ("payload", "x"),
        ("payload", None),
    ],
)
def test_parse_envelope_should_raise_when_field_is_ill_typed(field: str, value) -> None:
    document = envelope_dict("ProductChanged", {})
    document[field] = value

    with pytest.raises(MalformedEventError):
        parse_envelope(json.dumps(document))


@pytest.mark.parametrize("event_type", ["ProductChanged", "OrderAccepted", "ReportRequested"])
@pytest.mark.parametrize("version", [0, 2])
def test_parse_envelope_should_raise_when_version_unsupported_for_known_type(event_type: str, version: int) -> None:
    body = envelope_body(event_type, {}, version=version)

    with pytest.raises(MalformedEventError, match="not supported"):
        parse_envelope(body)


def test_parse_product_changed_should_return_payload_when_valid() -> None:
    product_id = new_id()

    parsed = parse_product_changed(product_payload(productId=product_id, name="Tea", productVersion=7))

    assert (parsed.product_id, parsed.name, parsed.product_version) == (product_id, "Tea", 7)


@pytest.mark.parametrize(
    "overrides",
    [
        {"productId": "nope"},
        {"productId": None},
        {"name": ""},
        {"name": 12},
        {"productVersion": "3"},
        {"productVersion": 3.5},
        {"productVersion": False},
    ],
)
def test_parse_product_changed_should_raise_when_field_invalid(overrides: dict) -> None:
    with pytest.raises(MalformedEventError):
        parse_product_changed(product_payload(**overrides))


@pytest.mark.parametrize("field", ["productId", "name", "productVersion"])
def test_parse_product_changed_should_raise_when_field_missing(field: str) -> None:
    payload = product_payload()
    del payload[field]

    with pytest.raises(MalformedEventError):
        parse_product_changed(payload)


def test_parse_order_accepted_should_return_lines_when_valid() -> None:
    payload = order_payload(lines=[line_payload(quantity="2.5", unitPrice="10.10"), line_payload(unitName=None)])

    parsed = parse_order_accepted(payload)

    assert parsed.order_id == payload["orderId"]
    assert parsed.client_id == payload["clientId"]
    assert len(parsed.lines) == 2
    assert parsed.lines[0].quantity == Decimal("2.5")
    assert parsed.lines[0].unit_price == Decimal("10.10")
    assert parsed.lines[0].coefficient == Decimal(12)
    assert parsed.lines[1].unit_name is None


def test_parse_order_accepted_should_accept_empty_lines() -> None:
    parsed = parse_order_accepted(order_payload(lines=[]))

    assert parsed.lines == ()


def test_parse_order_accepted_should_ignore_unknown_optional_fields() -> None:
    payload = order_payload(currency="KZT", sourceOrderId="SF-1")

    assert parse_order_accepted(payload).order_id == payload["orderId"]


@pytest.mark.parametrize("field", ["quantity", "unitPrice", "coefficient"])
@pytest.mark.parametrize("value", [2, 2.5, None])
def test_parse_order_accepted_should_raise_when_decimal_is_not_a_string(field: str, value) -> None:
    payload = order_payload(lines=[line_payload(**{field: value})])

    with pytest.raises(MalformedEventError, match="decimal string"):
        parse_order_accepted(payload)


@pytest.mark.parametrize("value", ["abc", "", "1,5", "NaN", "Infinity", "-Infinity"])
def test_parse_order_accepted_should_raise_when_decimal_text_is_not_finite_number(value: str) -> None:
    payload = order_payload(lines=[line_payload(quantity=value)])

    with pytest.raises(MalformedEventError):
        parse_order_accepted(payload)


@pytest.mark.parametrize(
    "overrides",
    [
        {"lines": "none"},
        {"lines": None},
        {"lines": [5]},
        {"lines": [line_payload(productId="bad")]},
        {"lines": [line_payload(unitName=3)]},
        {"orderId": "bad"},
        {"clientId": 1},
    ],
)
def test_parse_order_accepted_should_raise_when_structure_invalid(overrides: dict) -> None:
    with pytest.raises(MalformedEventError):
        parse_order_accepted(order_payload(**overrides))


def test_parse_order_accepted_should_raise_when_lines_missing() -> None:
    payload = order_payload()
    del payload["lines"]

    with pytest.raises(MalformedEventError, match="lines must be an array"):
        parse_order_accepted(payload)


def test_parse_report_requested_should_return_payload_when_valid() -> None:
    payload = report_payload()

    parsed = parse_report_requested(payload)

    assert parsed.request_id == payload["requestId"]
    assert parsed.client_id == payload["clientId"]
    assert parsed.report_type == "sales-by-product"
    assert (parsed.period_from, parsed.period_to) == (date(2026, 11, 1), date(2026, 11, 30))


def test_parse_report_requested_should_accept_single_day_period() -> None:
    parsed = parse_report_requested(report_payload(**{"from": "2026-11-05", "to": "2026-11-05"}))

    assert parsed.period_from == parsed.period_to == date(2026, 11, 5)


def test_parse_report_requested_should_raise_when_from_is_after_to() -> None:
    with pytest.raises(MalformedEventError, match="is after"):
        parse_report_requested(report_payload(**{"from": "2026-12-01", "to": "2026-11-30"}))


@pytest.mark.parametrize(
    "value",
    ["2026-1-01", "20261101", "01-11-2026", "2026-11-01T00:00:00Z", " 2026-11-01", "2026/11/01", "２０２６-11-01"],
)
def test_parse_report_requested_should_raise_when_date_format_is_not_iso_day(value: str) -> None:
    with pytest.raises(MalformedEventError, match="YYYY-MM-DD"):
        parse_report_requested(report_payload(**{"from": value}))


@pytest.mark.parametrize("value", ["2026-02-30", "2026-13-01", "2026-00-10"])
def test_parse_report_requested_should_raise_when_date_is_not_on_calendar(value: str) -> None:
    with pytest.raises(MalformedEventError, match="calendar date"):
        parse_report_requested(report_payload(**{"to": value}))


@pytest.mark.parametrize("field", ["requestId", "clientId", "reportType", "from", "to"])
def test_parse_report_requested_should_raise_when_field_missing(field: str) -> None:
    payload = report_payload()
    del payload[field]

    with pytest.raises(MalformedEventError):
        parse_report_requested(payload)


@pytest.mark.parametrize("overrides", [{"requestId": "x"}, {"clientId": 4}, {"reportType": ""}, {"from": 20261101}])
def test_parse_report_requested_should_raise_when_field_ill_typed(overrides: dict) -> None:
    with pytest.raises(MalformedEventError):
        parse_report_requested(report_payload(**overrides))
