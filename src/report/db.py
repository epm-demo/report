import logging
import ssl
from collections.abc import Iterator
from contextlib import contextmanager

import pg8000.dbapi
from botocore.exceptions import BotoCoreError, ClientError

from report.aws import build_rds_client
from report.config import Settings

logger = logging.getLogger(__name__)


class DatabaseError(RuntimeError):
    pass


def _resolve_password(settings: Settings) -> str:
    if not settings.db_iam_auth:
        return settings.db_password
    return build_rds_client(settings).generate_db_auth_token(
        DBHostname=settings.db_host,
        Port=settings.db_port,
        DBUsername=settings.db_user,
        Region=settings.aws_region,
    )


def connect(settings: Settings) -> pg8000.dbapi.Connection:
    ssl_context = ssl.create_default_context(cafile=settings.db_ssl_ca_file) if settings.db_ssl else None
    try:
        password = _resolve_password(settings)
        return pg8000.dbapi.connect(
            host=settings.db_host,
            port=settings.db_port,
            database=settings.db_name,
            user=settings.db_user,
            password=password,
            ssl_context=ssl_context,
        )
    except (pg8000.dbapi.Error, OSError, BotoCoreError, ClientError) as error:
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
            logger.debug("Closing a broken connection failed")
        self._connection = None
