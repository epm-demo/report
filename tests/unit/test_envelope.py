import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from unit_support import envelope_body, envelope_dict, line_payload, order_payload, product_payload, report_payload

from report.envelope import (
    MalformedEventError,
    OrderAcceptedPayload,
    ProductChangedPayload,
    ReportRequestedPayload,
    parse_envelope,
    parse_order_accepted,
    parse_product_changed,
    parse_report_requested,
)
from report.orders import OrderLine

PRODUCT_ID = "3c8a1f52-7d4e-4b19-a6c2-8e0f5d3b7a91"
CLIENT_ID = "5d2b7e64-0c1f-4a8e-b3f9-7a6c2e9d1b40"
ORDER_ID = "9a41c7d2-5e3b-4f60-8c1d-2b7e9f0a6d35"
REQUEST_ID = "e7f3b2a1-4c5d-4e6f-9a8b-1c2d3e4f5a6b"

PAYLOAD_PARSERS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "ProductChanged": parse_product_changed,
    "OrderAccepted": parse_order_accepted,
    "ReportRequested": parse_report_requested,
}


def parse_message(body: Any) -> Any:
    envelope = parse_envelope(body)
    return PAYLOAD_PARSERS[envelope.event_type](envelope.payload)


def envelope_with(**fields: Any) -> str:
    return json.dumps({**envelope_dict("ProductChanged", product_payload()), **fields})


def envelope_without(field: str) -> str:
    document = envelope_dict("ProductChanged", product_payload())
    del document[field]
    return json.dumps(document)


def product_with(**fields: Any) -> str:
    return envelope_body("ProductChanged", product_payload(**fields))


def order_with(**fields: Any) -> str:
    return envelope_body("OrderAccepted", order_payload(**fields))


def order_line_with(**fields: Any) -> str:
    return order_with(lines=[line_payload(**fields)])


def report_with(**fields: Any) -> str:
    return envelope_body("ReportRequested", report_payload(**fields))


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param(
            envelope_body("ProductChanged", product_payload(productId=PRODUCT_ID, name="Tea", productVersion=7)),
            ProductChangedPayload(PRODUCT_ID, "Tea", 7),
            id="ProductChanged",
        ),
        pytest.param(
            envelope_body(
                "OrderAccepted",
                order_payload(
                    orderId=ORDER_ID,
                    clientId=CLIENT_ID,
                    currency="KZT",
                    lines=[line_payload(productId=PRODUCT_ID, unitName=None, quantity="2.5", unitPrice="10.10")],
                ),
            ),
            OrderAcceptedPayload(
                ORDER_ID, CLIENT_ID, (OrderLine(PRODUCT_ID, None, Decimal(12), Decimal("2.5"), Decimal("10.10")),)
            ),
            id="OrderAccepted",
        ),
        pytest.param(
            envelope_body(
                "ReportRequested",
                report_payload(requestId=REQUEST_ID, clientId=CLIENT_ID, **{"from": "2026-11-05", "to": "2026-11-05"}),
            ),
            ReportRequestedPayload(REQUEST_ID, CLIENT_ID, "sales-by-product", date(2026, 11, 5), date(2026, 11, 5)),
            id="ReportRequested",
        ),
    ],
)
def test_parse_should_return_typed_payload_when_message_is_valid(body: str, expected: Any) -> None:
    assert parse_message(body) == expected


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(None, id="body not a string"),
        pytest.param("{not json", id="not JSON"),
        pytest.param("[]", id="envelope not an object"),
        pytest.param(envelope_without("eventId"), id="eventId missing"),
        pytest.param(envelope_with(eventId="not-a-uuid"), id="eventId not a UUID"),
        pytest.param(envelope_with(eventType="  "), id="eventType blank"),
        pytest.param(envelope_with(version="1"), id="version a string"),
        pytest.param(envelope_with(version=True), id="version a boolean"),
        pytest.param(envelope_body("OrderAccepted", order_payload(), version=2), id="unsupported version"),
        pytest.param(envelope_with(occurredAt="2026-12-07T09:15:30"), id="occurredAt without offset"),
        pytest.param(envelope_with(occurredAt="yesterday"), id="occurredAt not an instant"),
        pytest.param(envelope_without("payload"), id="payload missing"),
        pytest.param(envelope_with(payload=[]), id="payload not an object"),
        pytest.param(product_with(productId="nope"), id="productId not a UUID"),
        pytest.param(product_with(name=""), id="product name empty"),
        pytest.param(product_with(productVersion="3"), id="productVersion a string"),
        pytest.param(order_with(clientId=1), id="clientId not a string"),
        pytest.param(order_with(lines=None), id="lines missing"),
        pytest.param(order_with(lines=[5]), id="line not an object"),
        pytest.param(order_line_with(unitName=3), id="unitName not a string"),
        pytest.param(order_line_with(quantity=2), id="quantity a JSON number"),
        pytest.param(order_line_with(unitPrice="1,5"), id="unitPrice not a decimal"),
        pytest.param(order_line_with(coefficient="NaN"), id="coefficient not finite"),
        pytest.param(report_with(reportType=""), id="reportType empty"),
        pytest.param(report_with(**{"from": "2026-11-1"}), id="from not YYYY-MM-DD"),
        pytest.param(report_with(**{"from": "２０２６-11-01"}), id="from with non-ASCII digits"),
        pytest.param(report_with(**{"to": "2026-02-30"}), id="to not a calendar date"),
        pytest.param(report_with(**{"from": "2026-12-01", "to": "2026-11-30"}), id="from after to"),
    ],
)
def test_parse_should_raise_malformed_event_when_message_is_invalid(body: Any) -> None:
    with pytest.raises(MalformedEventError):
        parse_message(body)
