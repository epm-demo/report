import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

MIN_URL_TTL_SECONDS = 1
MAX_URL_TTL_SECONDS = 604_800
DEFAULT_ENDPOINT_URL = "http://127.0.0.1:5000"
TRUE_VALUES = frozenset({"true", "1", "yes"})
FALSE_VALUES = frozenset({"false", "0", "no"})
BUNDLED_RDS_CA_FILE = Path(__file__).parent / "certs" / "rds-global-bundle.pem"


class ConfigurationError(ValueError):
    pass


def _read_int(
    environ: Mapping[str, str], name: str, default: int, minimum: int | None = None, maximum: int | None = None
) -> int:
    raw = environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise ConfigurationError(f"{name} must be an integer, got {raw!r}") from error
    if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
        raise ConfigurationError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


def _read_bool(environ: Mapping[str, str], name: str, default: bool) -> bool:
    raw = environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    normalized = raw.strip().lower()
    if normalized in TRUE_VALUES:
        return True
    if normalized in FALSE_VALUES:
        return False
    raise ConfigurationError(f"{name} must be true or false, got {raw!r}")


def _read_optional(environ: Mapping[str, str], name: str, default: str | None = None) -> str | None:
    value = environ.get(name, default or "").strip()
    return value or None


def _read_ca_file(environ: Mapping[str, str], name: str, default: Path | None) -> str | None:
    configured = _read_optional(environ, name)
    if configured is None:
        return str(default) if default is not None else None
    if not Path(configured).is_file():
        raise ConfigurationError(f"{name} must point to an existing file, got {configured!r}")
    return configured


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    db_ssl: bool
    aws_endpoint_url: str | None
    aws_region: str
    topic_arn: str | None
    topic_name: str
    queue_name: str
    bucket: str
    url_ttl_seconds: int
    log_level: str
    db_iam_auth: bool = False
    db_ssl_ca_file: str | None = None

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> "Settings":
        db_iam_auth = _read_bool(environ, "REPORT_DB_IAM_AUTH", False)
        return cls(
            db_host=environ.get("REPORT_DB_HOST", "127.0.0.1"),
            db_port=_read_int(environ, "REPORT_DB_PORT", 5432),
            db_name=environ.get("REPORT_DB_NAME", "report"),
            db_user=environ.get("REPORT_DB_USER", "report"),
            db_password=environ.get("REPORT_DB_PASSWORD", "report"),
            db_ssl=db_iam_auth or _read_bool(environ, "REPORT_DB_SSL", False),
            aws_endpoint_url=_read_optional(environ, "REPORT_AWS_ENDPOINT_URL", DEFAULT_ENDPOINT_URL),
            aws_region=environ.get("REPORT_AWS_REGION", "us-east-1"),
            topic_arn=_read_optional(environ, "REPORT_TOPIC_ARN"),
            topic_name=environ.get("REPORT_TOPIC_NAME", "events"),
            queue_name=environ.get("REPORT_QUEUE_NAME", "report"),
            bucket=environ.get("REPORT_BUCKET", "reports"),
            url_ttl_seconds=_read_int(
                environ, "REPORT_URL_TTL_SECONDS", 3600, MIN_URL_TTL_SECONDS, MAX_URL_TTL_SECONDS
            ),
            log_level=environ.get("REPORT_LOG_LEVEL", "INFO"),
            db_iam_auth=db_iam_auth,
            db_ssl_ca_file=_read_ca_file(
                environ, "REPORT_DB_SSL_CA_FILE", BUNDLED_RDS_CA_FILE if db_iam_auth else None
            ),
        )
