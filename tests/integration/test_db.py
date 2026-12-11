import re
from collections.abc import Iterator
from dataclasses import replace

import pg8000.dbapi
import pytest

from integration.support import execute, fetch_all
from report.config import Settings
from report.db import DatabaseError, DatabaseSession, connect

pytestmark = pytest.mark.integration


@pytest.fixture
def session(settings: Settings) -> Iterator[DatabaseSession]:
    database_session = DatabaseSession(settings)
    yield database_session
    database_session.discard_if_broken()
    database_session().close()


def backend_pid(connection: pg8000.dbapi.Connection) -> int:
    return fetch_all(connection, "SELECT pg_backend_pid()")[0][0]


def test_discard_if_broken_should_keep_connection_when_it_is_alive(session: DatabaseSession) -> None:
    connection = session()

    session.discard_if_broken()

    assert session() is connection


def test_discard_if_broken_should_reconnect_when_server_closed_the_connection(
    session: DatabaseSession, db: pg8000.dbapi.Connection
) -> None:
    broken = session()
    execute(db, "SELECT pg_terminate_backend(%s)", (backend_pid(broken),))

    session.discard_if_broken()

    assert session() is not broken
    assert fetch_all(session(), "SELECT 1") == [(1,)]


def test_connect_should_raise_database_error_without_password_when_credentials_are_wrong(settings: Settings) -> None:
    wrong = replace(settings, db_password="wrong-password")

    target = re.escape(f"{settings.db_host}:{settings.db_port}/{settings.db_name}")

    with pytest.raises(DatabaseError, match=target) as raised:
        connect(wrong)

    assert "wrong-password" not in str(raised.value)
