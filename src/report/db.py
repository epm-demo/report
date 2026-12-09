import logging
import ssl
from collections.abc import Iterator
from contextlib import contextmanager

import pg8000.dbapi

from report.config import Settings

logger = logging.getLogger(__name__)


class DatabaseError(RuntimeError):
    pass


def connect(settings: Settings) -> pg8000.dbapi.Connection:
    ssl_context = ssl.create_default_context() if settings.db_ssl else None
    try:
        return pg8000.dbapi.connect(
            host=settings.db_host,
            port=settings.db_port,
            database=settings.db_name,
            user=settings.db_user,
            password=settings.db_password,
            ssl_context=ssl_context,
        )
    except (pg8000.dbapi.Error, OSError) as error:
        raise DatabaseError(f"cannot connect to {settings.db_host}:{settings.db_port}/{settings.db_name}") from error


@contextmanager
def transaction(connection: pg8000.dbapi.Connection) -> Iterator[pg8000.dbapi.Cursor]:
    cursor = connection.cursor()
    try:
        yield cursor
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        cursor.close()


class DatabaseSession:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._connection: pg8000.dbapi.Connection | None = None

    def __call__(self) -> pg8000.dbapi.Connection:
        if self._connection is None:
            self._connection = connect(self._settings)
        return self._connection

    def discard_if_broken(self) -> None:
        if self._connection is not None and not self._is_alive(self._connection):
            self._close()

    @staticmethod
    def _is_alive(connection: pg8000.dbapi.Connection) -> bool:
        try:
            with transaction(connection) as cursor:
                cursor.execute("SELECT 1")
        except (pg8000.dbapi.Error, OSError):
            return False
        return True

    def _close(self) -> None:
        if self._connection is None:
            return
        try:
            self._connection.close()
        except (pg8000.dbapi.Error, OSError):
            logger.debug("closing a broken connection failed")
        self._connection = None
