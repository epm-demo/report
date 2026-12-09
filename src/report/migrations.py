import logging
from importlib import resources
from importlib.resources.abc import Traversable

import pg8000.dbapi

from report.db import transaction
from report.log_events import LogEvent
from report.logging_setup import log_extra

logger = logging.getLogger(__name__)

MIGRATION_LOCK_KEY = 7_265_704_001
MIGRATIONS_DIRECTORY = "migrations"


class MigrationError(RuntimeError):
    pass


def migrate(connection: pg8000.dbapi.Connection) -> list[str]:
    applied_now: list[str] = []
    with transaction(connection) as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK_KEY,))
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        already_applied = _read_applied_versions(cursor)
        for version, script in _discover_migrations():
            if version in already_applied:
                continue
            _apply(cursor, version, script)
            applied_now.append(version)
    for version in applied_now:
        logger.info("migration applied", extra=log_extra(LogEvent.MIGRATION_APPLIED, version=version))
    if not applied_now:
        logger.info("schema is up to date", extra=log_extra(LogEvent.MIGRATIONS_UP_TO_DATE))
    return applied_now


def _read_applied_versions(cursor: pg8000.dbapi.Cursor) -> set[str]:
    cursor.execute("SELECT version FROM schema_migrations")
    return {row[0] for row in cursor.fetchall()}


def _discover_migrations() -> list[tuple[str, Traversable]]:
    files = [f for f in resources.files("report").joinpath(MIGRATIONS_DIRECTORY).iterdir() if f.name.endswith(".sql")]
    return sorted(((f.name.removesuffix(".sql"), f) for f in files), key=lambda item: item[0])


def _apply(cursor: pg8000.dbapi.Cursor, version: str, script: Traversable) -> None:
    try:
        cursor.execute(script.read_text(encoding="utf-8"))
        cursor.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
    except pg8000.dbapi.Error as error:
        raise MigrationError(f"migration {version} failed") from error
