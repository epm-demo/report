from collections.abc import Callable, Sequence
from datetime import date, datetime
from importlib import resources

import pg8000.dbapi

from report.db import transaction
from report.orders import OrderLine
from report.sales_by_product import SalesByProductReport, SalesByProductRow

UPSERT_PRODUCT_SQL = (
    "INSERT INTO products (product_id, name, product_version) VALUES (%s::uuid, %s, %s) "
    "ON CONFLICT (product_id) DO UPDATE SET name = EXCLUDED.name, product_version = EXCLUDED.product_version "
    "WHERE products.product_version < EXCLUDED.product_version"
)
INSERT_ORDER_SQL = (
    "INSERT INTO orders (order_id, client_id, sold_at) VALUES (%s::uuid, %s::uuid, %s) "
    "ON CONFLICT (order_id) DO NOTHING"
)
INSERT_LINE_SQL = (
    "INSERT INTO order_lines (order_id, line_no, product_id, unit_name, coefficient, quantity, unit_price) "
    "VALUES (%s::uuid, %s, %s::uuid, %s, %s, %s, %s)"
)


def upsert_product(connection: pg8000.dbapi.Connection, product_id: str, name: str, product_version: int) -> bool:
    with transaction(connection) as cursor:
        cursor.execute(UPSERT_PRODUCT_SQL, (product_id, name, product_version))
        return cursor.rowcount == 1


def insert_accepted_order(
    connection: pg8000.dbapi.Connection,
    order_id: str,
    client_id: str,
    sold_at: datetime,
    lines: Sequence[OrderLine],
) -> bool:
    with transaction(connection) as cursor:
        cursor.execute(INSERT_ORDER_SQL, (order_id, client_id, sold_at))
        if cursor.rowcount != 1:
            return False
        for line_no, line in enumerate(lines, start=1):
            cursor.execute(
                INSERT_LINE_SQL,
                (order_id, line_no, line.product_id, line.unit_name, line.coefficient, line.quantity, line.unit_price),
            )
        return True


def find_sales_by_product(
    connection: pg8000.dbapi.Connection, client_id: str, period_from: date, period_to: date
) -> SalesByProductReport:
    query = resources.files("report").joinpath("reports", "sales-by-product.sql").read_text(encoding="utf-8")
    with transaction(connection) as cursor:
        cursor.execute(query, (client_id, period_from, period_to))
        rows = tuple(SalesByProductRow(*row) for row in cursor.fetchall())
    return SalesByProductReport(period_from=period_from, period_to=period_to, rows=rows)


class PostgresRepository:
    def __init__(self, connection_provider: Callable[[], pg8000.dbapi.Connection]) -> None:
        self._connection_provider = connection_provider

    def upsert_product(self, product_id: str, name: str, product_version: int) -> bool:
        return upsert_product(self._connection_provider(), product_id, name, product_version)

    def insert_accepted_order(
        self, order_id: str, client_id: str, sold_at: datetime, lines: Sequence[OrderLine]
    ) -> bool:
        return insert_accepted_order(self._connection_provider(), order_id, client_id, sold_at, lines)
