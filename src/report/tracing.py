import re
import secrets
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.trace import Span, SpanKind, format_span_id, format_trace_id
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

TRACEPARENT_ATTRIBUTE = "traceparent"
DEFAULT_FLAGS = "01"
TRACEPARENT_PATTERN = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})")
CONSUMER_SPAN_NAME = "report process"

_tracer = trace.get_tracer("report")
_propagator = TraceContextTextMapPropagator()


@dataclass(frozen=True)
class TraceContext:
    trace_id: str
    span_id: str
    flags: str


current_trace: ContextVar[TraceContext | None] = ContextVar("current_trace", default=None)


def _new_span_id() -> str:
    return secrets.token_hex(8)


def _is_nonzero(hex_value: str) -> bool:
    return any(char != "0" for char in hex_value)


def _read_traceparent(record: Mapping[str, Any]) -> str | None:
    attribute = (record.get("messageAttributes") or {}).get(TRACEPARENT_ATTRIBUTE)
    value = attribute.get("stringValue") if isinstance(attribute, Mapping) else None
    return value if isinstance(value, str) else None


def from_record(record: Mapping[str, Any]) -> TraceContext:
    match = TRACEPARENT_PATTERN.fullmatch(_read_traceparent(record) or "")
    if match and _is_nonzero(match.group(1)) and _is_nonzero(match.group(2)):
        return TraceContext(match.group(1), _new_span_id(), match.group(3))
    return TraceContext(secrets.token_hex(16), _new_span_id(), DEFAULT_FLAGS)


def outgoing_traceparent(context: TraceContext) -> str:
    return f"00-{context.trace_id}-{context.span_id}-{context.flags}"


def _parent_context(record: Mapping[str, Any]) -> Context:
    traceparent = _read_traceparent(record)
    return _propagator.extract({TRACEPARENT_ATTRIBUTE: traceparent} if traceparent else {})


def _context_of(span: Span, record: Mapping[str, Any]) -> TraceContext:
    if not span.is_recording():
        return from_record(record)
    span_context = span.get_span_context()
    return TraceContext(
        format_trace_id(span_context.trace_id),
        format_span_id(span_context.span_id),
        f"{span_context.trace_flags:02x}",
    )


@contextmanager
def trace_scope(record: Mapping[str, Any]) -> Iterator[TraceContext]:
    with _tracer.start_as_current_span(
        CONSUMER_SPAN_NAME, context=_parent_context(record), kind=SpanKind.CONSUMER
    ) as span:
        context = _context_of(span, record)
        token = current_trace.set(context)
        try:
            yield context
        finally:
            current_trace.reset(token)
