"""
Structured JSON logging configuration for the trading platform.

Features:
- JSON-formatted log lines (machine-parseable by log aggregators).
- Per-request trace_id injected via contextvars (set by TraceMiddleware).
- Helper get_logger() for consistent logger naming across modules.
"""

import json
import logging
import sys
import time
from contextvars import ContextVar

# ---------------------------------------------------------------------------
# Trace ID context variable – set once per request by TraceMiddleware
# ---------------------------------------------------------------------------

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="-")


# ---------------------------------------------------------------------------
# JSON Formatter
# ---------------------------------------------------------------------------

class JsonFormatter(logging.Formatter):
    """Emit each log record as a single JSON object on one line."""

    def format(self, record: logging.LogRecord) -> str:
        log_obj = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S"),
            "level":     record.levelname,
            "logger":    record.name,
            "message":   record.getMessage(),
            "trace_id":  trace_id_var.get("-"),
        }
        if record.exc_info:
            log_obj["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(log_obj)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

def configure_logging(level: int = logging.INFO) -> None:
    """
    Call once at application startup to configure root logger with JSON output.

    Args:
        level: Python logging level (default INFO).
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.setLevel(level)

    # Remove any default handlers that may have been attached
    root.handlers.clear()
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """
    Return a logger with the given name.

    Usage:
        logger = get_logger(__name__)
        logger.info("Portfolio summary fetched", extra={"portfolio_id": 1})
    """
    return logging.getLogger(name)
