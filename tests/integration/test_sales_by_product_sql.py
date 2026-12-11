from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest

from integration.support import Deliver, new_id, order_accepted, order_line, product_changed
from report.handler import Dependencies
from report.repositories import find_sales_by_product
from report.sales_by_product import SalesByProductReport

pytestmark = pytest.mark.integration

PERIOD_FROM = date(2026, 11, 1)
PERIOD_TO = date(2026, 11, 30)

type RunReport = Callable[..., SalesByProductReport]


@dataclass(frozen=True)
class SalesDataset:
    client_id: str
    oil_id: str
    buckwheat_id: str
    unnamed_id: str


@pytest.fixture
def run_report(dependencies: Dependencies) -> RunReport:
    def run(client_id: str, period_from: date = PERIOD_FROM, period_to: date = PERIOD_TO) -> SalesByProductReport:
        return find_sales_by_product(dependencies.database(), client_id, period_from, period_to)

    return run


@pytest.fixture
def dataset(deliver: Deliver) -> SalesDataset:
    data = SalesDataset(client_id=new_id(), oil_id=new_id(), buckwheat_id=new_id(), unnamed_id=new_id())
    deliver(
        product_changed(data.oil_id, "Sunflower oil 1 L", 1),
        product_changed(data.buckwheat_id, "Buckwheat 900 g", 1),
        order_accepted(
            new_id(),
            data.client_id,
            [
                order_line(data.oil_id, "2", "10200.00", coefficient="12", unit_name="box"),
                order_line(data.buckwheat_id, "3", "450.50"),
            ],
            "2026-11-01T00:00:00Z",
        ),
        order_accepted(
            new_id(),
            data.client_id,
            [
                order_line(data.oil_id, "5", "850.00"),
                order_line(data.unnamed_id, "4", "100.25", coefficient="2.5", unit_name="pack"),
            ],
            "2026-11-30T23:59:59Z",
        ),
        order_accepted(
            new_id(), data.client_id, [order_line(data.buckwheat_id, "100", "1000.00")], "2026-12-01T00:00:00Z"
        ),
        order_accepted(new_id(), data.client_id, [order_line(data.oil_id, "100", "850.00")], "2026-10-31T23:59:59Z"),
        order_accepted(new_id(), new_id(), [order_line(data.oil_id, "7", "850.00")], "2026-11-15T12:00:00Z"),
    )
    return data


def test_sales_by_product_should_sum_quantity_times_coefficient_as_base_quantity_when_units_differ(
    dataset: SalesDataset, run_report: RunReport
) -> None:
    report = run_report(dataset.client_id)

    assert {row.product_id: row.base_quantity for row in report.rows} == {
        dataset.oil_id: Decimal("29"),
        dataset.buckwheat_id: Decimal("3"),
        dataset.unnamed_id: Decimal("10"),
    }


def test_sales_by_product_should_sum_quantity_times_unit_price_as_amount_when_client_has_sales(
    dataset: SalesDataset, run_report: RunReport
) -> None:
    report = run_report(dataset.client_id)

    assert {row.product_id: row.amount for row in report.rows} == {
        dataset.oil_id: Decimal("24650.00"),
        dataset.buckwheat_id: Decimal("1351.50"),
        dataset.unnamed_id: Decimal("401.00"),
    }


def test_sales_by_product_should_order_rows_by_amount_descending_when_client_has_sales(
    dataset: SalesDataset, run_report: RunReport
) -> None:
    report = run_report(dataset.client_id)

    assert [row.product_id for row in report.rows] == [dataset.oil_id, dataset.buckwheat_id, dataset.unnamed_id]


def test_sales_by_product_should_total_amount_across_rows_when_client_has_sales(
    dataset: SalesDataset, run_report: RunReport
) -> None:
    report = run_report(dataset.client_id)

    assert report.total_amount == Decimal("26402.50")


def test_sales_by_product_should_use_product_id_as_name_when_product_is_unknown(
    dataset: SalesDataset, run_report: RunReport
) -> None:
    report = run_report(dataset.client_id)

    assert {row.product_id: row.product_name for row in report.rows} == {
        dataset.oil_id: "Sunflower oil 1 L",
        dataset.buckwheat_id: "Buckwheat 900 g",
        dataset.unnamed_id: dataset.unnamed_id,
    }


def test_sales_by_product_should_exclude_orders_when_client_differs(
    dataset: SalesDataset, run_report: RunReport
) -> None:
    report = run_report(new_id())

    assert report.rows == ()


@pytest.mark.parametrize(
    ("occurred_at", "is_included"),
    [
        pytest.param("2026-11-01T00:00:00Z", True, id="midnight-on-from"),
        pytest.param("2026-10-31T23:59:59Z", False, id="last-second-before-from"),
        pytest.param("2026-11-30T23:59:59Z", True, id="last-second-of-to"),
        pytest.param("2026-12-01T00:00:00Z", False, id="midnight-after-to"),
        pytest.param("2026-12-01T05:59:59+06:00", True, id="offset-instant-inside-utc-to"),
        pytest.param("2026-11-01T05:59:59+06:00", False, id="offset-instant-before-utc-from"),
    ],
)
def test_sales_by_product_should_include_sale_only_when_it_falls_in_inclusive_utc_days(
    deliver: Deliver, run_report: RunReport, occurred_at: str, is_included: bool
) -> None:
    client_id = new_id()
    deliver(order_accepted(new_id(), client_id, [order_line(new_id(), "1", "10.00")], occurred_at))

    report = run_report(client_id)

    assert bool(report.rows) is is_included


def test_sales_by_product_should_return_no_rows_and_zero_total_when_period_has_no_sales(
    dataset: SalesDataset, run_report: RunReport
) -> None:
    report = run_report(dataset.client_id, date(2026, 9, 1), date(2026, 9, 30))

    assert (report.rows, report.total_amount) == ((), Decimal(0))
