from pathlib import Path

import pytest

from report.config import BUNDLED_RDS_CA_FILE, ConfigurationError, Settings


def test_from_env_should_disable_iam_auth_when_variable_is_missing() -> None:
    settings = Settings.from_env({})

    assert settings.db_iam_auth is False
    assert settings.db_ssl is False
    assert settings.db_ssl_ca_file is None


@pytest.mark.parametrize("raw", ["true", "TRUE", "1", "yes"])
def test_from_env_should_enable_iam_auth_when_variable_is_true(raw: str) -> None:
    assert Settings.from_env({"REPORT_DB_IAM_AUTH": raw}).db_iam_auth is True


def test_from_env_should_reject_iam_auth_when_value_is_invalid() -> None:
    with pytest.raises(ConfigurationError, match="REPORT_DB_IAM_AUTH"):
        Settings.from_env({"REPORT_DB_IAM_AUTH": "maybe"})


def test_from_env_should_force_ssl_when_iam_auth_is_enabled_and_ssl_is_off() -> None:
    settings = Settings.from_env({"REPORT_DB_IAM_AUTH": "true", "REPORT_DB_SSL": "false"})

    assert settings.db_ssl is True


def test_from_env_should_keep_ssl_setting_when_iam_auth_is_disabled() -> None:
    settings = Settings.from_env({"REPORT_DB_IAM_AUTH": "false", "REPORT_DB_SSL": "true"})

    assert settings.db_ssl is True


def test_from_env_should_default_ca_file_to_bundled_one_when_iam_auth_is_enabled() -> None:
    settings = Settings.from_env({"REPORT_DB_IAM_AUTH": "true"})

    assert settings.db_ssl_ca_file == str(BUNDLED_RDS_CA_FILE)


def test_from_env_should_use_configured_ca_file_when_iam_auth_is_enabled(tmp_path: Path) -> None:
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("pem")

    settings = Settings.from_env({"REPORT_DB_IAM_AUTH": "true", "REPORT_DB_SSL_CA_FILE": str(ca_file)})

    assert settings.db_ssl_ca_file == str(ca_file)


def test_from_env_should_use_configured_ca_file_when_iam_auth_is_disabled(tmp_path: Path) -> None:
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("pem")

    assert Settings.from_env({"REPORT_DB_SSL_CA_FILE": str(ca_file)}).db_ssl_ca_file == str(ca_file)


def test_from_env_should_reject_ca_file_when_it_does_not_exist(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="REPORT_DB_SSL_CA_FILE"):
        Settings.from_env({"REPORT_DB_SSL_CA_FILE": str(tmp_path / "missing.pem")})


def test_bundled_ca_file_should_exist_and_contain_certificates() -> None:
    assert BUNDLED_RDS_CA_FILE.is_file()
    assert BUNDLED_RDS_CA_FILE.read_text().count("-----BEGIN CERTIFICATE-----") > 0
