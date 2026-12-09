from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from unit_support import FakeConnection, new_id, order_line

from report.repositories import PostgresRepository, find_sales_by_product, insert_accepted_order, upsert_product
from report.sales_by_product import SalesByProductRow

SOLD_AT = datetime(2026, 12, 7, 9, 15, 30, tzinfo=UTC)


def test_upsert_product_should_return_true_and_commit_when_row_written() -> None:
    connection = FakeConnection(rowcounts=[1])
    product_id = new_id()

    applied = upsert_product(connection, product_id, "Tea", 4)

    assert applied is True
    assert connection.cursor_instance.executed[0][1] == (product_id, "Tea", 4)
    assert connection.commits == 1
    assert connection.rollbacks == 0


def test_upsert_product_should_return_false_when_version_is_not_newer() -> None:
    assert upsert_product(FakeConnection(rowcounts=[0]), new_id(), "Tea", 1) is False


def test_insert_accepted_order_should_insert_header_and_numbered_lines() -> None:
    connection = FakeConnection(rowcounts=[1, 1, 1])
    lines = [order_line(), order_line(unit_name=None)]
    order_id, client_id = new_id(), new_id()

    stored = insert_accepted_order(connection, order_id, client_id, SOLD_AT, lines)

    executed = connection.cursor_instance.executed
    assert stored is True
    assert executed[0][1] == (order_id, client_id, SOLD_AT)
    assert [params[:2] for _, params in executed[1:]] == [(order_id, 1), (order_id, 2)]
    assert connection.commits == 1


def test_insert_accepted_order_should_write_no_lines_when_order_already_exists() -> None:
    connection = FakeConnection(rowcounts=[0])

    stored = insert_accepted_order(connection, new_id(), new_id(), SOLD_AT, [order_line()])

    assert stored is False
    assert len(connection.cursor_instance.executed) == 1


def test_insert_accepted_order_should_roll_back_when_a_line_fails() -> None:
    connection = FakeConnection(rowcounts=[1])

    def fail(sql: str, params: tuple = ()) -> None:
        if "order_lines" in sql:
            raise ValueError("bad line")
        connection.cursor_instance.rowcount = 1

    connection.cursor_instance.execute = fail

    with pytest.raises(ValueError, match="bad line"):
        insert_accepted_order(connection, new_id(), new_id(), SOLD_AT, [order_line()])

    assert connection.rollbacks == 1
    assert connection.commits == 0


def test_find_sales_by_product_should_bind_parameters_and_map_rows() -> None:
    product_id = new_id()
    connection = FakeConnection(rows=[(product_id, "Tea", Decimal(3), Decimal("30.50"))])
    client_id = new_id()

    report = find_sales_by_product(connection, client_id, date(2026, 11, 1), date(2026, 11, 30))

    _, params = connection.cursor_instance.executed[0]
    assert params == (client_id, date(2026, 11, 1), date(2026, 11, 30))
    assert report.rows == (SalesByProductRow(product_id, "Tea", Decimal(3), Decimal("30.50")),)
    assert (report.period_from, report.period_to) == (date(2026, 11, 1), date(2026, 11, 30))


def test_find_sales_by_product_should_return_empty_rows_when_no_sales() -> None:
    report = find_sales_by_product(FakeConnection(), new_id(), date(2026, 11, 1), date(2026, 11, 30))

    assert report.rows == ()


def test_postgres_repository_should_use_connection_from_provider() -> None:
    connection = FakeConnection(rowcounts=[1])
    repository = PostgresRepository(lambda: connection)

    assert repository.upsert_product(new_id(), "Tea", 2) is True
    assert connection.commits == 1


def test_postgres_repository_should_insert_order_through_provider_connection() -> None:
    connection = FakeConnection(rowcounts=[1, 1])
    repository = PostgresRepository(lambda: connection)

    stored = repository.insert_accepted_order(new_id(), new_id(), SOLD_AT, [order_line()])

    assert stored is True
    assert len(connection.cursor_instance.executed) == 2
