import re
import secrets
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

TRACEPARENT_ATTRIBUTE = "traceparent"
DEFAULT_FLAGS = "01"
TRACEPARENT_PATTERN = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})")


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
    return f"00-{context.trace_id}-{_new_span_id()}-{context.flags}"


@contextmanager
def trace_scope(record: Mapping[str, Any]) -> Iterator[TraceContext]:
    context = from_record(record)
    token = current_trace.set(context)
    try:
        yield context
    finally:
        current_trace.reset(token)
