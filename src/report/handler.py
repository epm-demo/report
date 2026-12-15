import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Any

from report.aws import build_s3_client, build_sns_client
from report.clock import utc_now
from report.config import Settings
from report.consumers import ConsumerContext, dispatch
from report.db import DatabaseSession
from report.envelope import MalformedEventError, parse_envelope
from report.log_events import LogEvent
from report.logging_setup import configure_logging, log_extra
from report.migrations import migrate
from report.publisher import ReportReadyPublisher
from report.report_catalog import get_pipeline
from report.repositories import PostgresRepository
from report.storage import ReportStorage
from report.tracing import trace_scope

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Dependencies:
    database: DatabaseSession
    repository: PostgresRepository
    storage: ReportStorage
    publisher: ReportReadyPublisher
    clock: Callable[[], datetime] = utc_now


def build_dependencies(settings: Settings) -> Dependencies:
    session = DatabaseSession(settings)
    migrate(session())
    return Dependencies(
        database=session,
        repository=PostgresRepository(session),
        storage=ReportStorage(build_s3_client(settings), settings.bucket, settings.url_ttl_seconds),
        publisher=ReportReadyPublisher(build_sns_client(settings), settings.topic_name, settings.topic_arn),
    )


@cache
def _load_dependencies() -> Dependencies:
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    return build_dependencies(settings)


def process_record(record: Mapping[str, Any], context: ConsumerContext) -> None:
    dispatch(parse_envelope(record.get("body")), context)


def process_batch(event: Mapping[str, Any], deps: Dependencies) -> dict[str, list[dict[str, str]]]:
    records = event.get("Records", [])
    failures: list[dict[str, str]] = []
    if records:
        deps.database.discard_if_broken()
        context = ConsumerContext(
            connection_provider=deps.database,
            repository=deps.repository,
            find_pipeline=get_pipeline,
            storage=deps.storage,
            publisher=deps.publisher,
            clock=deps.clock,
        )
        failures = [
            {"itemIdentifier": record["messageId"]} for record in records if not _try_process(record, context, deps)
        ]
    logger.info(
        "Batch processed",
        extra=log_extra(LogEvent.BATCH_PROCESSED, total=len(records), failed=len(failures)),
    )
    return {"batchItemFailures": failures}


def _try_process(record: Mapping[str, Any], context: ConsumerContext, deps: Dependencies) -> bool:
    with trace_scope(record):
        return _process_guarded(record, context, deps)


def _process_guarded(record: Mapping[str, Any], context: ConsumerContext, deps: Dependencies) -> bool:
    try:
        process_record(record, context)
        return True
    except MalformedEventError as error:
        logger.error(
            "Message cannot be processed and is left for the dead-letter queue",
            extra=log_extra(LogEvent.EVENT_UNPROCESSABLE, messageId=record["messageId"], reason=str(error)),
        )
    except Exception:
        logger.exception(
            "Message failed and is left for redelivery",
            extra=log_extra(LogEvent.EVENT_FAILED, messageId=record["messageId"]),
        )
    deps.database.discard_if_broken()
    return False


def lambda_handler(event: Mapping[str, Any], context: Any) -> dict[str, list[dict[str, str]]]:
    return process_batch(event, _load_dependencies())
