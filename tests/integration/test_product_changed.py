from typing import Any

import pg8000.dbapi
import pytest

from integration.support import Deliver, fetch_all, new_id, product_changed

pytestmark = pytest.mark.integration


def stored_product(db: pg8000.dbapi.Connection, product_id: str) -> list[tuple[Any, ...]]:
    return fetch_all(db, "SELECT name, product_version FROM products WHERE product_id = %s::uuid", (product_id,))


def test_product_changed_should_insert_product_when_unknown(deliver: Deliver, db: pg8000.dbapi.Connection) -> None:
    product_id = new_id()

    result = deliver(product_changed(product_id, "Sunflower oil 1 L", 3))

    assert result == {"batchItemFailures": []}
    assert stored_product(db, product_id) == [("Sunflower oil 1 L", 3)]


def test_product_changed_should_ignore_event_when_version_is_older(
    deliver: Deliver, db: pg8000.dbapi.Connection
) -> None:
    product_id = new_id()
    deliver(product_changed(product_id, "Current name", 5))

    result = deliver(product_changed(product_id, "Stale name", 4))

    assert result == {"batchItemFailures": []}
    assert stored_product(db, product_id) == [("Current name", 5)]


def test_product_changed_should_ignore_redelivery_when_version_is_equal(
    deliver: Deliver, db: pg8000.dbapi.Connection
) -> None:
    product_id = new_id()
    deliver(product_changed(product_id, "Current name", 5))

    deliver(product_changed(product_id, "Same version other name", 5))

    assert stored_product(db, product_id) == [("Current name", 5)]


def test_product_changed_should_apply_event_when_version_is_newer(
    deliver: Deliver, db: pg8000.dbapi.Connection
) -> None:
    product_id = new_id()
    deliver(product_changed(product_id, "Old name", 5))

    deliver(product_changed(product_id, "New name", 6))

    assert stored_product(db, product_id) == [("New name", 6)]


def test_lambda_handler_should_insert_product_when_invoked_cold(
    cold_lambda: Deliver, db: pg8000.dbapi.Connection
) -> None:
    product_id = new_id()

    result = cold_lambda(product_changed(product_id, "Buckwheat 900 g", 1))

    assert result == {"batchItemFailures": []}
    assert stored_product(db, product_id) == [("Buckwheat 900 g", 1)]
