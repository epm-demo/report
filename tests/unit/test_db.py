import ssl

import pytest
from pg8000.dbapi import InterfaceError
from unit_support import FakeConnection

from report.config import Settings
from report.db import DatabaseSession, connect, transaction


def test_transaction_should_commit_and_close_cursor_when_block_succeeds() -> None:
    connection = FakeConnection()

    with transaction(connection) as cursor:
        cursor.execute("SELECT 1")

    assert (connection.commits, connection.rollbacks) == (1, 0)
    assert connection.cursor_instance.closed is True


def test_transaction_should_roll_back_and_reraise_when_block_fails() -> None:
    connection = FakeConnection()

    with pytest.raises(RuntimeError, match="boom"), transaction(connection):
        raise RuntimeError("boom")

    assert (connection.commits, connection.rollbacks) == (0, 1)
    assert connection.cursor_instance.closed is True


class ClosableConnection(FakeConnection):
    def __init__(self, alive: bool) -> None:
        super().__init__()
        self.alive = alive
        self.closed = False
        if not alive:
            self.cursor_instance.execute = self._fail

    @staticmethod
    def _fail(sql: str, params: tuple = ()) -> None:
        raise InterfaceError("connection is closed")

    def close(self) -> None:
        self.closed = True


def session_with(connection: ClosableConnection | None) -> DatabaseSession:
    session = DatabaseSession(Settings.from_env({}))
    session._connection = connection
    return session


def test_discard_if_broken_should_keep_connection_when_it_is_alive() -> None:
    connection = ClosableConnection(alive=True)
    session = session_with(connection)

    session.discard_if_broken()

    assert session() is connection
    assert connection.closed is False


def test_discard_if_broken_should_close_and_forget_connection_when_it_is_broken() -> None:
    connection = ClosableConnection(alive=False)
    session = session_with(connection)

    session.discard_if_broken()

    assert connection.closed is True
    assert session._connection is None


def test_discard_if_broken_should_do_nothing_when_no_connection_was_opened() -> None:
    session = session_with(None)

    session.discard_if_broken()

    assert session._connection is None


def test_connect_should_pass_ssl_context_when_db_ssl_is_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict = {}
    monkeypatch.setattr("report.db.pg8000.dbapi.connect", lambda **kwargs: captured.update(kwargs))

    connect(Settings.from_env({"REPORT_DB_SSL": "true"}))

    assert isinstance(captured["ssl_context"], ssl.SSLContext)


def test_connect_should_not_pass_ssl_context_when_db_ssl_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict = {}
    monkeypatch.setattr("report.db.pg8000.dbapi.connect", lambda **kwargs: captured.update(kwargs))

    connect(Settings.from_env({}))

    assert captured["ssl_context"] is None
