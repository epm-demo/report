from datetime import UTC, datetime, timedelta, timezone

import pytest
from unit_support import FIXED_NOW, PRESIGNED_URL, FakeS3

from report.storage import ReportStorage


def make_storage(s3: FakeS3, ttl: int = 3600, now: datetime = FIXED_NOW) -> ReportStorage:
    return ReportStorage(s3, "test-bucket", ttl, clock=lambda: now)


@pytest.mark.parametrize(
    "now",
    [
        pytest.param(FIXED_NOW, id="UTC clock"),
        pytest.param(datetime(2026, 12, 7, 14, 15, 30, tzinfo=timezone(timedelta(hours=5))), id="offset clock"),
    ],
)
def test_store_should_expire_in_utc_at_now_plus_ttl_when_report_is_stored(s3: FakeS3, now: datetime) -> None:
    stored = make_storage(s3, ttl=7200, now=now).store("req-1", b"x")

    assert stored.expires_at == datetime(2026, 12, 7, 11, 15, 30, tzinfo=UTC)
    assert stored.expires_at.utcoffset() == timedelta(0)


def test_store_should_presign_get_with_same_ttl_as_expiry_when_report_is_stored(s3: FakeS3) -> None:
    stored = make_storage(s3, ttl=900).store("req-1", b"x")

    assert s3.presign_calls == [("get_object", {"Bucket": "test-bucket", "Key": "reports/req-1.pdf"}, 900)]
    assert stored.download_url == PRESIGNED_URL


def test_store_should_not_presign_when_upload_fails(s3: FakeS3) -> None:
    def fail(**kwargs) -> None:
        raise ConnectionError("s3 down")

    s3.put_object = fail

    with pytest.raises(ConnectionError):
        make_storage(s3).store("req-1", b"x")

    assert s3.presign_calls == []
