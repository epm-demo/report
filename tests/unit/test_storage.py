from datetime import UTC, datetime, timedelta, timezone

import pytest
from unit_support import FIXED_NOW, PRESIGNED_URL, FakeS3

from report.storage import ReportStorage, report_key


def make_storage(s3: FakeS3, ttl: int = 3600, now: datetime = FIXED_NOW) -> ReportStorage:
    return ReportStorage(s3, "test-bucket", ttl, clock=lambda: now)


def test_report_key_should_derive_from_request_id() -> None:
    assert report_key("abc-123") == "reports/abc-123.pdf"


def test_store_should_put_pdf_at_key_derived_from_request_id(s3: FakeS3) -> None:
    make_storage(s3).store("req-1", b"%PDF-body")

    assert s3.put_calls == [
        {"Bucket": "test-bucket", "Key": "reports/req-1.pdf", "Body": b"%PDF-body", "ContentType": "application/pdf"}
    ]


def test_store_should_expire_at_now_plus_ttl(s3: FakeS3) -> None:
    stored = make_storage(s3, ttl=7200).store("req-1", b"x")

    assert stored.expires_at == FIXED_NOW + timedelta(seconds=7200)


def test_store_should_return_utc_expiry_when_clock_has_offset(s3: FakeS3) -> None:
    local_now = datetime(2026, 12, 7, 14, 15, 30, tzinfo=timezone(timedelta(hours=5)))

    stored = make_storage(s3, ttl=60, now=local_now).store("req-1", b"x")

    assert stored.expires_at == datetime(2026, 12, 7, 9, 16, 30, tzinfo=UTC)
    assert stored.expires_at.utcoffset() == timedelta(0)


def test_store_should_presign_get_with_same_ttl_as_expiry(s3: FakeS3) -> None:
    stored = make_storage(s3, ttl=900).store("req-1", b"x")

    assert s3.presign_calls == [("get_object", {"Bucket": "test-bucket", "Key": "reports/req-1.pdf"}, 900)]
    assert stored.download_url == PRESIGNED_URL
    assert stored.key == "reports/req-1.pdf"


def test_store_should_overwrite_same_key_when_request_is_redelivered(s3: FakeS3) -> None:
    storage = make_storage(s3)

    first = storage.store("req-1", b"x")
    second = storage.store("req-1", b"x")

    assert first.key == second.key
    assert [call["Key"] for call in s3.put_calls] == ["reports/req-1.pdf"] * 2


def test_store_should_not_presign_when_upload_fails(s3: FakeS3) -> None:
    def fail(**kwargs) -> None:
        raise ConnectionError("s3 down")

    s3.put_object = fail

    with pytest.raises(ConnectionError):
        make_storage(s3).store("req-1", b"x")

    assert s3.presign_calls == []
