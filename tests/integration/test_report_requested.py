import io
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import requests
from pypdf import PdfReader

from integration.support import (
    REPORT_READY,
    SALES_BY_PRODUCT,
    Deliver,
    ReceivedEvent,
    ReportReadyInbox,
    new_id,
    order_accepted,
    order_line,
    product_changed,
    report_requested,
)

pytestmark = pytest.mark.integration

PERIOD_FROM = "2026-11-01"
PERIOD_TO = "2026-11-30"
URL_TTL = timedelta(hours=1)
EXPIRY_TOLERANCE = timedelta(minutes=1)
ARRIVAL_TIMEOUT_SECONDS = 10
ABSENCE_WAIT_SECONDS = 3


@dataclass(frozen=True)
class DeliveredRequest:
    request_id: str
    client_id: str
    requested_at: datetime
    result: dict[str, list[dict[str, str]]]


def object_keys(s3_client: Any, bucket: str, request_id: str) -> list[str]:
    response = s3_client.list_objects_v2(Bucket=bucket, Prefix=f"reports/{request_id}")
    return [item["Key"] for item in response.get("Contents", [])]


@pytest.fixture
def client_with_sales(deliver: Deliver) -> str:
    client_id, oil_id, buckwheat_id = new_id(), new_id(), new_id()
    deliver(
        product_changed(oil_id, "Sunflower oil 1 L", 1),
        product_changed(buckwheat_id, "Buckwheat 900 g", 1),
        order_accepted(
            new_id(),
            client_id,
            [order_line(oil_id, "2", "10200.00", coefficient="12", unit_name="box"), order_line(oil_id, "5", "850.00")],
            "2026-11-10T10:00:00Z",
        ),
        order_accepted(new_id(), client_id, [order_line(buckwheat_id, "3", "450.50")], "2026-11-20T10:00:00Z"),
    )
    return client_id


@pytest.fixture
def delivered_request(deliver: Deliver, client_with_sales: str) -> DeliveredRequest:
    request_id = new_id()
    requested_at = datetime.now(UTC)
    result = deliver(report_requested(request_id, client_with_sales, PERIOD_FROM, PERIOD_TO))
    return DeliveredRequest(request_id, client_with_sales, requested_at, result)


@pytest.fixture
def report_ready(report_ready_inbox: ReportReadyInbox, delivered_request: DeliveredRequest) -> ReceivedEvent:
    received = report_ready_inbox.collect(delivered_request.request_id, ARRIVAL_TIMEOUT_SECONDS)
    assert len(received) == 1, f"expected one ReportReady, got {received}"
    return received[0]


def test_report_requested_should_report_no_failure_when_report_is_built(delivered_request: DeliveredRequest) -> None:
    assert delivered_request.result == {"batchItemFailures": []}


def test_report_requested_should_store_pdf_under_request_key_when_report_is_built(
    delivered_request: DeliveredRequest, s3_client: Any, bucket: str
) -> None:
    stored = s3_client.head_object(Bucket=bucket, Key=f"reports/{delivered_request.request_id}.pdf")

    assert stored["ContentType"] == "application/pdf"


def test_report_requested_should_publish_url_to_pdf_with_totals_when_report_is_built(
    report_ready: ReceivedEvent,
) -> None:
    response = requests.get(report_ready.envelope["payload"]["downloadUrl"], timeout=10)

    text = PdfReader(io.BytesIO(response.content)).pages[0].extract_text()
    assert response.status_code == 200
    assert "Sunflower oil 1 L 29 24650.00" in text
    assert "Buckwheat 900 g 3 1351.50" in text
    assert "Total 26001.50" in text


def test_report_requested_should_publish_report_ready_with_event_type_attribute_when_report_is_built(
    report_ready: ReceivedEvent,
) -> None:
    assert (report_ready.event_type_attribute, report_ready.envelope["eventType"]) == (REPORT_READY, REPORT_READY)


def test_report_requested_should_publish_report_ready_with_every_payload_field_when_report_is_built(
    report_ready: ReceivedEvent, delivered_request: DeliveredRequest
) -> None:
    payload = report_ready.envelope["payload"]

    assert set(payload) == {"requestId", "clientId", "reportType", "downloadUrl", "expiresAt"}
    assert (payload["requestId"], payload["clientId"], payload["reportType"]) == (
        delivered_request.request_id,
        delivered_request.client_id,
        SALES_BY_PRODUCT,
    )
    assert f"reports/{delivered_request.request_id}.pdf" in payload["downloadUrl"]


def test_report_requested_should_set_expiry_about_one_hour_ahead_when_ttl_is_default(
    report_ready: ReceivedEvent, delivered_request: DeliveredRequest
) -> None:
    expires_at = datetime.strptime(report_ready.envelope["payload"]["expiresAt"], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=UTC
    )

    assert abs(expires_at - (delivered_request.requested_at + URL_TTL)) < EXPIRY_TOLERANCE


def test_report_requested_should_keep_one_object_when_request_is_redelivered(
    deliver: Deliver, client_with_sales: str, s3_client: Any, bucket: str
) -> None:
    request_id = new_id()
    event = report_requested(request_id, client_with_sales, PERIOD_FROM, PERIOD_TO)
    deliver(event)

    result = deliver(event)

    assert result == {"batchItemFailures": []}
    assert object_keys(s3_client, bucket, request_id) == [f"reports/{request_id}.pdf"]


def test_report_requested_should_publish_report_ready_again_with_same_event_id_when_request_is_redelivered(
    deliver: Deliver, client_with_sales: str, report_ready_inbox: ReportReadyInbox
) -> None:
    request_id = new_id()
    event = report_requested(request_id, client_with_sales, PERIOD_FROM, PERIOD_TO)
    deliver(event)
    first = report_ready_inbox.collect(request_id, ARRIVAL_TIMEOUT_SECONDS)

    deliver(event)

    second = report_ready_inbox.collect(request_id, ARRIVAL_TIMEOUT_SECONDS)
    assert len(first) == 1
    assert len(second) == 1
    assert second[0].envelope["payload"]["requestId"] == request_id
    assert second[0].envelope["eventId"] == first[0].envelope["eventId"]


def test_report_requested_should_store_no_object_when_report_type_is_unknown(
    deliver: Deliver, client_with_sales: str, s3_client: Any, bucket: str
) -> None:
    request_id = new_id()

    deliver(report_requested(request_id, client_with_sales, PERIOD_FROM, PERIOD_TO, report_type="sales-by-region"))

    assert object_keys(s3_client, bucket, request_id) == []


def test_report_requested_should_publish_no_report_ready_when_report_type_is_unknown(
    deliver: Deliver, client_with_sales: str, report_ready_inbox: ReportReadyInbox
) -> None:
    request_id = new_id()

    deliver(report_requested(request_id, client_with_sales, PERIOD_FROM, PERIOD_TO, report_type="sales-by-region"))

    assert report_ready_inbox.collect(request_id, ABSENCE_WAIT_SECONDS) == []


def test_report_requested_should_report_no_failure_when_report_type_is_unknown(
    deliver: Deliver, client_with_sales: str
) -> None:
    result = deliver(
        report_requested(new_id(), client_with_sales, PERIOD_FROM, PERIOD_TO, report_type="sales-by-region")
    )

    assert result == {"batchItemFailures": []}
