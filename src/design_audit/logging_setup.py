"""Structured, observable logging.

"Be observable" is one of the five required agent traits. Every step the agent
takes emits a structured event so a human can reconstruct exactly what happened:
what it queried, what it found, how it classified it, and what it decided.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone


class _JsonFormatter(logging.Formatter):
    """Render each log record as a single JSON line (machine-parseable)."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
        }
        if hasattr(record, "data") and isinstance(record.data, dict):  # type: ignore[attr-defined]
            payload.update(record.data)  # type: ignore[attr-defined]
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name: str = "design_audit", *, json_logs: bool = False,
               level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:  # already configured
        return logger
    logger.setLevel(level)
    handler = logging.StreamHandler(sys.stderr)
    if json_logs:
        handler.setFormatter(_JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s  %(levelname)-7s  %(message)s",
                              datefmt="%H:%M:%S")
        )
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def log_event(logger: logging.Logger, event: str, **data) -> None:
    """Emit a structured event with arbitrary key/value context."""
    logger.info(event, extra={"data": data})
