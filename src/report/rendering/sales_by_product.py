import hashlib
import io
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pdfme.document import PDFDocument

from report.clock import require_utc
from report.rendering.text import to_pdf_safe_text
from report.sales_by_product import SalesByProductReport, SalesByProductRow

TITLE = "Sales by product"
NO_SALES_MESSAGE = "No sales in this period"
TOTAL_LABEL = "Total"
COLUMN_HEADERS = ("Product", "Quantity (base units)", "Amount")
COLUMN_WIDTHS = (275, 120, 120)
PAGE_MARGIN = 40
BASE_FONT_SIZE = 10
TITLE_FONT_SIZE = 18
CELL_MARGIN = 4
AMOUNT_STEP = Decimal("0.01")
GENERATED_AT_FORMAT = "%Y-%m-%d %H:%M:%S UTC"


def render_sales_by_product(report: SalesByProductReport, generated_at: datetime) -> bytes:
    generated_at_utc = require_utc(generated_at, "generated_at")
    document = PDFDocument(_build_document(report, generated_at_utc))
    document.run()
    document.pdf.base.trailer["ID"] = _document_ids(report, generated_at_utc)
    buffer = io.BytesIO()
    document.output(buffer)
    return buffer.getvalue()


def format_quantity(quantity: Decimal) -> str:
    if quantity == 0:
        return "0"
    return format(quantity.normalize(), "f")


def format_amount(amount: Decimal) -> str:
    return format(amount.quantize(AMOUNT_STEP, rounding=ROUND_HALF_UP), "f")


def _build_document(report: SalesByProductReport, generated_at: datetime) -> dict[str, Any]:
    content = [
        _paragraph(TITLE, size=TITLE_FONT_SIZE, bold=True),
        _paragraph(f"Period: {report.period_from.isoformat()} – {report.period_to.isoformat()} (inclusive, UTC)"),
        _paragraph(f"Generated at: {generated_at.strftime(GENERATED_AT_FORMAT)}"),
        _body(report),
    ]
    return {
        "style": {"s": BASE_FONT_SIZE},
        "sections": [{"style": {"page_size": "a4", "margin": PAGE_MARGIN}, "content": content}],
    }


def _body(report: SalesByProductReport) -> dict[str, Any]:
    if not report.rows:
        return _paragraph(NO_SALES_MESSAGE, bold=True, space_before=CELL_MARGIN * 3)
    return _table(report)


def _paragraph(text: str, size: int = BASE_FONT_SIZE, bold: bool = False, space_before: int = 0) -> dict[str, Any]:
    return {
        ".": to_pdf_safe_text(text),
        "style": {"s": size, "b": bold, "text_align": "l"},
        "margin_top": space_before,
        "margin_bottom": CELL_MARGIN,
    }


def _table(report: SalesByProductReport) -> dict[str, Any]:
    rows = [_header_row(), *(_data_row(row) for row in report.rows), _total_row(report.total_amount)]
    return {
        "widths": list(COLUMN_WIDTHS),
        "style": {"cell_margin": CELL_MARGIN},
        "table": rows,
    }


def _header_row() -> list[dict[str, Any]]:
    return [_cell(header, bold=True, align="l" if index == 0 else "r") for index, header in enumerate(COLUMN_HEADERS)]


def _data_row(row: SalesByProductRow) -> list[dict[str, Any]]:
    return [
        _cell(row.product_name),
        _cell(format_quantity(row.base_quantity), align="r"),
        _cell(format_amount(row.amount), align="r"),
    ]


def _total_row(total_amount: Decimal) -> list[dict[str, Any]]:
    return [
        _cell(TOTAL_LABEL, bold=True),
        _cell("", bold=True),
        _cell(format_amount(total_amount), bold=True, align="r"),
    ]


def _cell(text: str, bold: bool = False, align: str = "l") -> dict[str, Any]:
    return {".": to_pdf_safe_text(text), "style": {"b": bold, "text_align": align}}


def _document_ids(report: SalesByProductReport, generated_at: datetime) -> list[bytes]:
    digest = hashlib.sha256(f"{report!r}|{generated_at.isoformat()}".encode()).hexdigest()[:32]
    identifier = f"<{digest}>".encode("latin-1")
    return [identifier, identifier]
