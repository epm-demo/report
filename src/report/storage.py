import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from report.clock import utc_now
from report.log_events import LogEvent
from report.logging_setup import log_extra

logger = logging.getLogger(__name__)

PDF_CONTENT_TYPE = "application/pdf"


@dataclass(frozen=True)
class StoredReport:
    key: str
    download_url: str
    expires_at: datetime


def report_key(request_id: str) -> str:
    return f"reports/{request_id}.pdf"


class ReportStorage:
    def __init__(
        self,
        s3_client: Any,
        bucket: str,
        url_ttl_seconds: int,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._s3_client = s3_client
        self._bucket = bucket
        self._url_ttl_seconds = url_ttl_seconds
        self._clock = clock

    def store(self, request_id: str, pdf: bytes) -> StoredReport:
        key = report_key(request_id)
        now = self._clock().astimezone(UTC)
        self._s3_client.put_object(Bucket=self._bucket, Key=key, Body=pdf, ContentType=PDF_CONTENT_TYPE)
        stored = StoredReport(
            key=key,
            download_url=self._presign(key),
            expires_at=now + timedelta(seconds=self._url_ttl_seconds),
        )
        logger.info("Report uploaded", extra=log_extra(LogEvent.REPORT_UPLOADED, requestId=request_id, key=key))
        return stored

    def _presign(self, key: str) -> str:
        return self._s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=self._url_ttl_seconds,
        )
