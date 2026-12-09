import pytest

from report.config import MAX_URL_TTL_SECONDS, ConfigurationError, Settings


def test_from_env_should_use_local_defaults_when_environment_is_empty() -> None:
    settings = Settings.from_env({})

    assert settings.db_host == "127.0.0.1"
    assert settings.db_port == 5432
    assert settings.db_name == "report"
    assert settings.db_ssl is False
    assert settings.aws_endpoint_url == "http://127.0.0.1:5000"
    assert settings.aws_region == "us-east-1"
    assert settings.topic_arn is None
    assert settings.topic_name == "events"
    assert settings.queue_name == "report"
    assert settings.bucket == "reports"
    assert settings.url_ttl_seconds == 3600
    assert settings.log_level == "INFO"


def test_from_env_should_apply_overrides_when_variables_are_set() -> None:
    environ = {
        "REPORT_DB_HOST": "db.internal",
        "REPORT_DB_PORT": "6543",
        "REPORT_DB_NAME": "reports_db",
        "REPORT_DB_USER": "reader",
        "REPORT_DB_PASSWORD": "pw",
        "REPORT_AWS_ENDPOINT_URL": "http://localhost:4566",
        "REPORT_AWS_REGION": "eu-west-1",
        "REPORT_TOPIC_ARN": "arn:aws:sns:eu-west-1:000000000000:events",
        "REPORT_TOPIC_NAME": "bus",
        "REPORT_QUEUE_NAME": "report-queue",
        "REPORT_BUCKET": "pdfs",
        "REPORT_URL_TTL_SECONDS": "120",
        "REPORT_LOG_LEVEL": "DEBUG",
    }

    settings = Settings.from_env(environ)

    assert (settings.db_host, settings.db_port, settings.db_name) == ("db.internal", 6543, "reports_db")
    assert (settings.db_user, settings.db_password) == ("reader", "pw")
    assert settings.aws_endpoint_url == "http://localhost:4566"
    assert settings.aws_region == "eu-west-1"
    assert settings.topic_arn == "arn:aws:sns:eu-west-1:000000000000:events"
    assert (settings.topic_name, settings.queue_name, settings.bucket) == ("bus", "report-queue", "pdfs")
    assert settings.url_ttl_seconds == 120
    assert settings.log_level == "DEBUG"


@pytest.mark.parametrize("value", ["", "   "])
def test_from_env_should_treat_endpoint_as_none_when_blank(value: str) -> None:
    assert Settings.from_env({"REPORT_AWS_ENDPOINT_URL": value}).aws_endpoint_url is None


def test_from_env_should_treat_topic_arn_as_none_when_blank() -> None:
    assert Settings.from_env({"REPORT_TOPIC_ARN": " "}).topic_arn is None


@pytest.mark.parametrize("value", ["", "  "])
def test_from_env_should_use_default_when_integer_is_blank(value: str) -> None:
    settings = Settings.from_env({"REPORT_DB_PORT": value, "REPORT_URL_TTL_SECONDS": value})

    assert (settings.db_port, settings.url_ttl_seconds) == (5432, 3600)


@pytest.mark.parametrize("value", ["abc", "54.32", "1e3", "0x10"])
def test_from_env_should_raise_when_port_is_not_an_integer(value: str) -> None:
    with pytest.raises(ConfigurationError, match="REPORT_DB_PORT"):
        Settings.from_env({"REPORT_DB_PORT": value})


@pytest.mark.parametrize("value", ["abc", "1.5", "one hour"])
def test_from_env_should_raise_when_ttl_is_not_an_integer(value: str) -> None:
    with pytest.raises(ConfigurationError, match="REPORT_URL_TTL_SECONDS"):
        Settings.from_env({"REPORT_URL_TTL_SECONDS": value})


@pytest.mark.parametrize("value", ["0", "-5", str(MAX_URL_TTL_SECONDS + 1)])
def test_from_env_should_raise_when_ttl_is_out_of_range(value: str) -> None:
    with pytest.raises(ConfigurationError, match="between 1 and 604800"):
        Settings.from_env({"REPORT_URL_TTL_SECONDS": value})


@pytest.mark.parametrize("value", ["1", "604800"])
def test_from_env_should_accept_ttl_at_range_boundaries(value: str) -> None:
    assert Settings.from_env({"REPORT_URL_TTL_SECONDS": value}).url_ttl_seconds == int(value)


@pytest.mark.parametrize("value", ["true", "TRUE", " 1 ", "yes"])
def test_from_env_should_enable_db_ssl_when_value_is_true(value: str) -> None:
    assert Settings.from_env({"REPORT_DB_SSL": value}).db_ssl is True


@pytest.mark.parametrize("value", ["false", "0", "No"])
def test_from_env_should_disable_db_ssl_when_value_is_false(value: str) -> None:
    assert Settings.from_env({"REPORT_DB_SSL": value}).db_ssl is False


def test_from_env_should_use_default_when_db_ssl_is_blank() -> None:
    assert Settings.from_env({"REPORT_DB_SSL": " "}).db_ssl is False


def test_from_env_should_raise_when_db_ssl_is_not_a_boolean() -> None:
    with pytest.raises(ConfigurationError, match="REPORT_DB_SSL"):
        Settings.from_env({"REPORT_DB_SSL": "maybe"})
