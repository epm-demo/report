import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from report.log_events import LogEvent
from report.tracing import current_trace


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        trace = current_trace.get()
        if trace is not None:
            payload["traceId"] = trace.trace_id
        event = getattr(record, "event", None)
        if event is not None:
            payload["event"] = str(event)
        payload.update(getattr(record, "fields", None) or {})
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def log_extra(event: LogEvent, **fields: Any) -> dict[str, Any]:
    return {"event": event, "fields": fields}


class JsonStreamHandler(logging.StreamHandler):
    def __init__(self) -> None:
        super().__init__(sys.stdout)
        self.setFormatter(JsonFormatter())


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    if not any(isinstance(handler, JsonStreamHandler) for handler in root.handlers):
        root.handlers = [JsonStreamHandler()]
