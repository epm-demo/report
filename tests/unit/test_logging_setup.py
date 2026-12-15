import json
import logging
import sys

from unit_support import record as sqs_record

from report.log_events import LogEvent
from report.logging_setup import JsonFormatter, log_extra
from report.tracing import trace_scope


def make_record(message: str, **extra) -> logging.LogRecord:
    record = logging.LogRecord("report.test", logging.INFO, __file__, 1, message, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_format_should_emit_json_with_event_code_and_fields_when_extra_is_given() -> None:
    record = make_record("hello", **log_extra(LogEvent.EVENT_RECEIVED, eventId="e-1", count=2))

    document = json.loads(JsonFormatter().format(record))

    assert document["message"] == "hello"
    assert document["level"] == "INFO"
    assert document["logger"] == "report.test"
    assert document["event"] == "EVENT_RECEIVED"
    assert document["eventId"] == "e-1"
    assert document["count"] == 2


def test_format_should_omit_event_when_record_has_no_event_code() -> None:
    document = json.loads(JsonFormatter().format(make_record("plain")))

    assert "event" not in document


def test_format_should_include_exception_text_when_exc_info_present() -> None:
    try:
        raise ValueError("bad value")
    except ValueError:
        record = make_record("failed")
        record.exc_info = sys.exc_info()

    document = json.loads(JsonFormatter().format(record))

    assert "ValueError: bad value" in document["exception"]


def test_json_formatter_should_include_trace_id_when_set() -> None:
    traceparent = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"

    with trace_scope(sqs_record("{}", traceparent)):
        document = json.loads(JsonFormatter().format(make_record("traced")))

    assert document["traceId"] == "4bf92f3577b34da6a3ce929d0e0e4736"


def test_json_formatter_should_omit_trace_id_when_no_trace_is_active() -> None:
    document = json.loads(JsonFormatter().format(make_record("untraced")))

    assert "traceId" not in document
