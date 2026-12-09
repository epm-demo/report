from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from types import MappingProxyType
from typing import Any

import pg8000.dbapi

from report.rendering.sales_by_product import render_sales_by_product
from report.repositories import find_sales_by_product

SALES_BY_PRODUCT = "sales-by-product"


class UnknownReportTypeError(LookupError):
    def __init__(self, report_type: str) -> None:
        super().__init__(f"No report registered for report type {report_type!r}")
        self.report_type = report_type


@dataclass(frozen=True)
class ReportPipeline[ReportT]:
    fetch: Callable[[pg8000.dbapi.Connection, str, date, date], ReportT]
    render: Callable[[ReportT, datetime], bytes]


REPORT_PIPELINES: Mapping[str, ReportPipeline[Any]] = MappingProxyType(
    {SALES_BY_PRODUCT: ReportPipeline(fetch=find_sales_by_product, render=render_sales_by_product)}
)


def get_pipeline(report_type: str) -> ReportPipeline[Any]:
    try:
        return REPORT_PIPELINES[report_type]
    except KeyError:
        raise UnknownReportTypeError(report_type) from None
