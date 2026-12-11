import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Any, Protocol

import pg8000.dbapi

from report.envelope import (
    ORDER_ACCEPTED,
    PRODUCT_CHANGED,
    REPORT_REQUESTED,
    Envelope,
    parse_order_accepted,
    parse_product_changed,
    parse_report_requested,
)
from report.log_events import LogEvent
from report.logging_setup import log_extra
from report.orders import OrderLine
from report.publisher import ReportReadyPublisher
from report.report_catalog import ReportPipeline, UnknownReportTypeError
from report.storage import ReportStorage

logger = logging.getLogger(__name__)


class ConsumerRepository(Protocol):
    def upsert_product(self, product_id: str, name: str, product_version: int) -> bool: ...

    def insert_accepted_order(
        self, order_id: str, client_id: str, sold_at: datetime, lines: Sequence[OrderLine]
    ) -> bool: ...


type PipelineLookup = Callable[[str], ReportPipeline[Any]]


@dataclass(frozen=True)
class ConsumerContext:
    connection_provider: Callable[[], pg8000.dbapi.Connection]
    repository: ConsumerRepository
    find_pipeline: PipelineLookup
    storage: ReportStorage
    publisher: ReportReadyPublisher
    clock: Callable[[], datetime]


type Consumer = Callable[[Envelope, ConsumerContext], None]


def consume_product_changed(envelope: Envelope, context: ConsumerContext) -> None:
    product = parse_product_changed(envelope.payload)
    applied = context.repository.upsert_product(product.product_id, product.name, product.product_version)
    fields = {
        "eventId": str(envelope.event_id),
        "productId": product.product_id,
        "productVersion": product.product_version,
    }
    if applied:
        logger.info("Product stored", extra=log_extra(LogEvent.PRODUCT_UPSERTED, **fields))
    else:
        logger.info("Stale ProductChanged ignored", extra=log_extra(LogEvent.PRODUCT_STALE_IGNORED, **fields))


def consume_order_accepted(envelope: Envelope, context: ConsumerContext) -> None:
    order = parse_order_accepted(envelope.payload)
    stored = context.repository.insert_accepted_order(
        order.order_id, order.client_id, envelope.occurred_at, order.lines
    )
    fields = {"eventId": str(envelope.event_id), "orderId": order.order_id, "lineCount": len(order.lines)}
    if stored:
        logger.info("Accepted order stored", extra=log_extra(LogEvent.ORDER_STORED, **fields))
    else:
        logger.info("Repeated OrderAccepted ignored", extra=log_extra(LogEvent.ORDER_DUPLICATE_IGNORED, **fields))


def consume_report_requested(envelope: Envelope, context: ConsumerContext) -> None:
    request = parse_report_requested(envelope.payload)
    try:
        pipeline = context.find_pipeline(request.report_type)
    except UnknownReportTypeError:
        logger.warning(
            "Report request for an unknown report type ignored",
            extra=log_extra(LogEvent.REPORT_TYPE_UNKNOWN, requestId=request.request_id, reportType=request.report_type),
        )
        return
    report = pipeline.fetch(context.connection_provider(), request.client_id, request.period_from, request.period_to)
    pdf = pipeline.render(report, context.clock())
    logger.info(
        "Report built",
        extra=log_extra(LogEvent.REPORT_BUILT, requestId=request.request_id, pdfBytes=len(pdf)),
    )
    stored = context.storage.store(request.request_id, pdf)
    context.publisher.publish(
        request.request_id, request.client_id, request.report_type, stored.download_url, stored.expires_at
    )


CONSUMERS: Mapping[str, Consumer] = MappingProxyType(
    {
        PRODUCT_CHANGED: consume_product_changed,
        ORDER_ACCEPTED: consume_order_accepted,
        REPORT_REQUESTED: consume_report_requested,
    }
)


def dispatch(envelope: Envelope, context: ConsumerContext) -> None:
    consumer = CONSUMERS.get(envelope.event_type)
    if consumer is None:
        logger.warning(
            "Event type has no consumer and is ignored",
            extra=log_extra(
                LogEvent.EVENT_IGNORED_UNKNOWN_TYPE, eventId=str(envelope.event_id), eventType=envelope.event_type
            ),
        )
        return
    logger.info(
        "Event received",
        extra=log_extra(LogEvent.EVENT_RECEIVED, eventId=str(envelope.event_id), eventType=envelope.event_type),
    )
    consumer(envelope, context)
