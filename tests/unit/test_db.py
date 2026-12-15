import ssl
from dataclasses import replace
from typing import Any

import pg8000.dbapi
import pytest
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from report import db
from report.config import BUNDLED_RDS_CA_FILE, Settings
from report.db import DatabaseError, connect

SETTINGS = Settings.from_env({"REPORT_DB_HOST": "db.example.test", "REPORT_DB_PORT": "5433", "REPORT_DB_USER": "app"})


class FakeRds:
    def __init__(self) -> None:
        self.token_calls: list[dict[str, Any]] = []
        self.error: Exception | None = None

    def generate_db_auth_token(self, **kwargs: Any) -> str:
        if self.error is not None:
            raise self.error
        self.token_calls.append(kwargs)
        return f"token-{len(self.token_calls)}"


@pytest.fixture
def rds(monkeypatch: pytest.MonkeyPatch) -> FakeRds:
    fake = FakeRds()
    monkeypatch.setattr(db, "build_rds_client", lambda settings: fake)
    return fake


@pytest.fixture
def pg_connect(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_connect(**kwargs: Any) -> object:
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(pg8000.dbapi, "connect", fake_connect)
    return calls


@pytest.fixture
def iam_settings() -> Settings:
    return replace(SETTINGS, db_iam_auth=True, db_ssl=True, db_ssl_ca_file=str(BUNDLED_RDS_CA_FILE))


def test_connect_should_use_configured_password_without_ssl_when_iam_auth_is_disabled(
    rds: FakeRds, pg_connect: list[dict[str, Any]]
) -> None:
    connect(replace(SETTINGS, db_password="secret"))

    assert pg_connect[0]["password"] == "secret"
    assert pg_connect[0]["ssl_context"] is None
    assert rds.token_calls == []


def test_connect_should_generate_token_for_host_port_user_and_region_when_iam_auth_is_enabled(
    iam_settings: Settings, rds: FakeRds, pg_connect: list[dict[str, Any]]
) -> None:
    connect(replace(iam_settings, aws_region="eu-west-1"))

    assert rds.token_calls == [
        {"DBHostname": "db.example.test", "Port": 5433, "DBUsername": "app", "Region": "eu-west-1"}
    ]


def test_connect_should_use_token_as_password_and_ignore_configured_password_when_iam_auth_is_enabled(
    iam_settings: Settings, rds: FakeRds, pg_connect: list[dict[str, Any]]
) -> None:
    connect(replace(iam_settings, db_password="ignored"))

    assert pg_connect[0]["password"] == "token-1"


def test_connect_should_generate_fresh_token_for_every_connection_when_iam_auth_is_enabled(
    iam_settings: Settings, rds: FakeRds, pg_connect: list[dict[str, Any]]
) -> None:
    connect(iam_settings)
    connect(iam_settings)

    assert len(rds.token_calls) == 2
    assert [call["password"] for call in pg_connect] == ["token-1", "token-2"]


def test_connect_should_pass_ssl_context_built_from_ca_file_when_ssl_is_enabled(
    iam_settings: Settings, rds: FakeRds, pg_connect: list[dict[str, Any]]
) -> None:
    connect(iam_settings)

    context = pg_connect[0]["ssl_context"]
    assert isinstance(context, ssl.SSLContext)
    assert len(context.get_ca_certs()) > 0


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(NoCredentialsError(), id="botocore error"),
        pytest.param(ClientError({"Error": {"Code": "AccessDenied"}}, "GenerateDBAuthToken"), id="client error"),
    ],
)
def test_connect_should_raise_database_error_when_token_generation_fails(
    iam_settings: Settings, rds: FakeRds, pg_connect: list[dict[str, Any]], error: BotoCoreError | ClientError
) -> None:
    rds.error = error

    with pytest.raises(DatabaseError) as raised:
        connect(iam_settings)

    assert raised.value.__cause__ is error
    assert pg_connect == []
