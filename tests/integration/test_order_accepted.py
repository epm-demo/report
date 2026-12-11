from datetime import UTC, datetime
from decimal import Decimal

import pg8000.dbapi
import pytest

from integration.support import Deliver, fetch_all, new_id, order_accepted, order_line

pytestmark = pytest.mark.integration


def test_order_accepted_should_store_sale_time_in_utc_when_occurred_at_has_offset(
    deliver: Deliver, db: pg8000.dbapi.Connection
) -> None:
    order_id = new_id()
    event = order_accepted(order_id, new_id(), [order_line(new_id(), "1", "10.00")], "2026-11-15T14:30:00+05:00")

    deliver(event)

    rows = fetch_all(db, "SELECT sold_at FROM orders WHERE order_id = %s::uuid", (order_id,))
    assert rows == [(datetime(2026, 11, 15, 9, 30, tzinfo=UTC),)]


def test_order_accepted_should_store_client_when_order_is_new(deliver: Deliver, db: pg8000.dbapi.Connection) -> None:
    order_id, client_id = new_id(), new_id()

    deliver(order_accepted(order_id, client_id, [order_line(new_id(), "1", "10.00")], "2026-11-15T09:30:00Z"))

    rows = fetch_all(db, "SELECT client_id::text FROM orders WHERE order_id = %s::uuid", (order_id,))
    assert rows == [(client_id,)]


def test_order_accepted_should_store_lines_in_payload_order_when_order_is_new(
    deliver: Deliver, db: pg8000.dbapi.Connection
) -> None:
    order_id, oil_id, buckwheat_id = new_id(), new_id(), new_id()
    lines = [
        order_line(oil_id, "2", "10200.00", coefficient="12", unit_name="box"),
        order_line(buckwheat_id, "3.5", "450.50"),
    ]

    deliver(order_accepted(order_id, new_id(), lines, "2026-11-15T09:30:00Z"))

    rows = fetch_all(
        db,
        "SELECT line_no, product_id::text, unit_name, coefficient, quantity, unit_price "
        "FROM order_lines WHERE order_id = %s::uuid ORDER BY line_no",
        (order_id,),
    )
    assert rows == [
        (1, oil_id, "box", Decimal("12"), Decimal("2"), Decimal("10200.00")),
        (2, buckwheat_id, "piece", Decimal("1"), Decimal("3.5"), Decimal("450.50")),
    ]


def test_order_accepted_should_store_order_once_when_order_id_is_redelivered(
    deliver: Deliver, db: pg8000.dbapi.Connection
) -> None:
    order_id, client_id, product_id = new_id(), new_id(), new_id()
    first = order_accepted(order_id, client_id, [order_line(product_id, "1", "10.00")], "2026-11-15T09:30:00Z")
    redelivered = order_accepted(
        order_id,
        client_id,
        [order_line(product_id, "9", "99.00"), order_line(new_id(), "1", "1.00")],
        "2026-11-16T09:30:00Z",
    )
    deliver(first)

    deliver(redelivered)

    orders = fetch_all(db, "SELECT sold_at FROM orders WHERE order_id = %s::uuid", (order_id,))
    lines = fetch_all(db, "SELECT quantity FROM order_lines WHERE order_id = %s::uuid", (order_id,))
    assert (orders, lines) == ([(datetime(2026, 11, 15, 9, 30, tzinfo=UTC),)], [(Decimal("1"),)])


def test_order_accepted_should_report_no_failure_when_order_id_is_redelivered(deliver: Deliver) -> None:
    event = order_accepted(new_id(), new_id(), [order_line(new_id(), "1", "10.00")], "2026-11-15T09:30:00Z")
    deliver(event)

    result = deliver(event)

    assert result == {"batchItemFailures": []}


def test_order_accepted_should_store_nothing_when_a_line_is_rejected_by_the_database(
    deliver: Deliver, db: pg8000.dbapi.Connection
) -> None:
    order_id = new_id()
    lines = [order_line(new_id(), "1", "10.00"), order_line(new_id(), "1", "10.00", unit_name="box\x00")]

    result = deliver(order_accepted(order_id, new_id(), lines, "2026-11-15T09:30:00Z"))

    assert len(result["batchItemFailures"]) == 1
    assert fetch_all(db, "SELECT order_id FROM orders WHERE order_id = %s::uuid", (order_id,)) == []
