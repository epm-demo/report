import io
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pypdf import PdfReader
from unit_support import FIXED_NOW, new_id

from report.clock import NaiveDatetimeError
from report.rendering.sales_by_product import format_amount, format_quantity, render_sales_by_product
from report.sales_by_product import SalesByProductReport, SalesByProductRow


def row(name: str, quantity: str, amount: str) -> SalesByProductRow:
    return SalesByProductRow(new_id(), name, Decimal(quantity), Decimal(amount))


def report_of(*rows: SalesByProductRow) -> SalesByProductReport:
    return SalesByProductReport(date(2026, 11, 1), date(2026, 11, 30), tuple(rows))


def pdf_text(pdf: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf))
    return "\n".join(page.extract_text() for page in reader.pages)


def page_count(pdf: bytes) -> int:
    return len(PdfReader(io.BytesIO(pdf)).pages)


def test_render_should_return_pdf_bytes_when_report_has_rows() -> None:
    pdf = render_sales_by_product(report_of(row("Tea", "1", "1")), FIXED_NOW)

    assert pdf.startswith(b"%PDF")
    assert page_count(pdf) == 1


def test_render_should_include_product_names_quantities_and_amounts_with_two_decimals() -> None:
    report = report_of(row("Sunflower oil", "24", "20400"), row("Green tea", "2.5", "13.5"))

    text = pdf_text(render_sales_by_product(report, FIXED_NOW))

    assert "Sunflower oil 24 20400.00" in text
    assert "Green tea 2.5 13.50" in text


def test_render_should_include_grand_total_when_report_has_rows() -> None:
    report = report_of(row("A", "1", "20400.00"), row("B", "2", "13.505"))

    text = pdf_text(render_sales_by_product(report, FIXED_NOW))

    assert "Total" in text
    assert "20413.51" in text


def test_render_should_show_title_period_and_generation_time() -> None:
    text = pdf_text(render_sales_by_product(report_of(row("A", "1", "1")), FIXED_NOW))

    assert "Sales by product" in text
    assert "2026-11-01" in text
    assert "2026-11-30" in text
    assert "Generated at: 2026-12-07 09:15:30 UTC" in text


def test_render_should_show_generation_time_in_utc_when_clock_has_offset() -> None:
    local = datetime(2026, 12, 7, 14, 15, 30, tzinfo=timezone(timedelta(hours=5)))

    text = pdf_text(render_sales_by_product(report_of(), local))

    assert "Generated at: 2026-12-07 09:15:30 UTC" in text


def test_render_should_show_no_sales_message_when_report_has_no_rows() -> None:
    text = pdf_text(render_sales_by_product(report_of(), FIXED_NOW))

    assert "No sales in this period" in text
    assert "Quantity (base units)" not in text


def test_render_should_not_show_no_sales_message_when_report_has_rows() -> None:
    text = pdf_text(render_sales_by_product(report_of(row("A", "1", "1")), FIXED_NOW))

    assert "No sales in this period" not in text


def test_render_should_replace_non_latin_text_with_question_marks_without_raising() -> None:
    report = report_of(row("Масло 🍵", "1", "1"))

    text = pdf_text(render_sales_by_product(report, FIXED_NOW))

    assert "????? ?" in text
    assert "Масло" not in text


def test_render_should_keep_winansi_dash_in_product_name() -> None:
    text = pdf_text(render_sales_by_product(report_of(row("Oil – 1 L", "1", "1")), FIXED_NOW))

    assert "Oil – 1 L" in text


def test_render_should_span_multiple_pages_when_there_are_many_rows() -> None:
    rows = [row(f"Product {index:04d}", "1", "1.00") for index in range(200)]

    pdf = render_sales_by_product(report_of(*rows), FIXED_NOW)

    text = pdf_text(pdf)
    assert page_count(pdf) > 1
    assert "Product 0000" in text
    assert "Product 0199" in text
    assert "200.00" in text


def test_render_should_be_deterministic_when_inputs_are_equal() -> None:
    report = report_of(row("A", "1", "1"))

    assert render_sales_by_product(report, FIXED_NOW) == render_sales_by_product(report, FIXED_NOW)


def test_render_should_raise_when_generated_at_is_naive() -> None:
    with pytest.raises(NaiveDatetimeError):
        render_sales_by_product(report_of(), datetime(2026, 12, 7, 9, 0))


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("0", "0.00"),
        ("5", "5.00"),
        ("5.1", "5.10"),
        ("2.005", "2.01"),
        ("2.004", "2.00"),
        ("-1.005", "-1.01"),
        ("1000000.5", "1000000.50"),
        ("1E+3", "1000.00"),
    ],
)
def test_format_amount_should_use_two_decimals_with_half_up_rounding(amount: str, expected: str) -> None:
    assert format_amount(Decimal(amount)) == expected


@pytest.mark.parametrize(
    ("quantity", "expected"),
    [("0", "0"), ("0.000", "0"), ("24", "24"), ("2.50", "2.5"), ("100", "100"), ("1E+2", "100"), ("0.125", "0.125")],
)
def test_format_quantity_should_drop_trailing_zeros_without_exponent(quantity: str, expected: str) -> None:
    assert format_quantity(Decimal(quantity)) == expected


def test_total_amount_should_sum_row_amounts() -> None:
    assert report_of(row("A", "1", "0.10"), row("B", "1", "0.20")).total_amount == Decimal("0.30")


def test_total_amount_should_be_zero_when_report_has_no_rows() -> None:
    assert report_of().total_amount == Decimal(0)
