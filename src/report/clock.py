from datetime import UTC, datetime


class NaiveDatetimeError(ValueError):
    def __init__(self, name: str) -> None:
        super().__init__(f"{name} must be timezone-aware")
        self.name = name


def utc_now() -> datetime:
    return datetime.now(UTC)


def require_utc(instant: datetime, name: str) -> datetime:
    if instant.tzinfo is None:
        raise NaiveDatetimeError(name)
    return instant.astimezone(UTC)
