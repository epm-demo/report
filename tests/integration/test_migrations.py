import pg8000.dbapi
import pytest

from integration.support import fetch_all
from report.config import Settings
from report.db import connect
from report.migrations import migrate

pytestmark = pytest.mark.integration

EXPECTED_TABLES = {"schema_migrations", "products", "orders", "order_lines"}


def test_migrate_should_apply_nothing_when_schema_is_already_current(
    settings: Settings, migrated_database: None
) -> None:
    connection = connect(settings)

    try:
        applied = migrate(connection)
    finally:
        connection.close()

    assert applied == []


def test_migrate_should_create_expected_tables_when_run(db: pg8000.dbapi.Connection) -> None:
    rows = fetch_all(db, "SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")

    assert {row[0] for row in rows} >= EXPECTED_TABLES


def test_migrate_should_record_initial_version_when_run(db: pg8000.dbapi.Connection) -> None:
    rows = fetch_all(db, "SELECT version FROM schema_migrations")

    assert ("001_initial_schema",) in rows
