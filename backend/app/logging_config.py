"""Centralized logging configuration with PII redaction.

Provides :func:`setup_logging` which configures the root logger with a
consistent format and a :class:`PIIRedactionFilter` that scrubs sensitive
data (emails, IPs, tokens, credentials, Discord usernames) from log
output before it reaches any handler.

In production (non-debug) mode, logs are emitted as single-line JSON
objects with ``timestamp``, ``level``, ``logger``, and ``message`` fields
for consumption by structured log aggregators (Loki, ELK, CloudWatch, etc.).
"""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Sequence

# ---------------------------------------------------------------------------
# PII patterns: each entry is (compiled regex, replacement string).
#
# Order matters -- more specific patterns should appear first so they are
# applied before broader ones can partially match.
# ---------------------------------------------------------------------------

PII_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Bearer tokens -- "Bearer <base64-ish>"
    (
        re.compile(r"Bearer\s+[A-Za-z0-9\-_\.]+", re.IGNORECASE),
        "Bearer [REDACTED_TOKEN]",
    ),
    # Key/value assignments: password=..., secret=..., token=..., api_key=...
    # Matches key=value (unquoted), key="value", key='value'
    (
        re.compile(
            r"""(?i)(password|secret|token|api_key)\s*[=:]\s*(['"]?)([^\s'"]+)\2""",
        ),
        r"\1=[REDACTED]",
    ),
    # Email addresses
    (
        re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"),
        "[REDACTED_EMAIL]",
    ),
    # IPv4 dotted-quad addresses (avoid matching version strings like 1.0.0)
    # Require at least one octet > 0 in positions that are unlikely for
    # version strings.  The pattern targets typical routable / private IPs.
    (
        re.compile(
            r"\b(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}"
            r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\b"
        ),
        "[REDACTED_IP]",
    ),
    # Discord @mentions  -- @username
    (
        re.compile(r"@[A-Za-z0-9_.]{2,32}"),
        "[REDACTED_USER]",
    ),
    # Discord legacy usernames -- username#0000
    (
        re.compile(r"[A-Za-z0-9_.]{2,32}#\d{4}"),
        "[REDACTED_USER]",
    ),
]


def _redact(text: str) -> str:
    """Apply all PII patterns to *text* and return the redacted result."""
    for pattern, replacement in PII_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class PIIRedactionFilter(logging.Filter):
    """Logging filter that scrubs PII from log records in-place.

    Applies :data:`PII_PATTERNS` to both ``record.msg`` (for literal
    strings passed to ``logger.info("text")``) and ``record.args`` (for
    ``logger.info("User %s", email)``-style calls where PII lands in the
    args tuple rather than the message template).

    Always returns ``True`` -- this filter modifies records, it never
    drops them.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        # Redact the message template itself
        if isinstance(record.msg, str):
            record.msg = _redact(record.msg)

        # Redact positional args (used with %-formatting)
        if record.args is not None:
            if isinstance(record.args, dict):
                record.args = {
                    k: _redact(str(v)) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, (tuple, list)):
                record.args = tuple(
                    _redact(str(a)) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


class JSONFormatter(logging.Formatter):
    """Emit each log record as a single-line JSON object.

    Fields: ``timestamp`` (ISO-8601 UTC), ``level``, ``logger``, ``message``.
    """

    def format(self, record: logging.LogRecord) -> str:
        # Let filters (PII redaction) run before we serialize
        message = record.getMessage()
        log_entry = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        if record.exc_info and record.exc_info[1] is not None:
            log_entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_entry, default=str)


def setup_logging(debug: bool = False) -> None:
    """Configure the root logger with a consistent format and PII redaction.

    Parameters
    ----------
    debug:
        If ``True``, sets the root logger to ``DEBUG`` and uses the
        human-readable console format.  Otherwise ``INFO`` with structured
        JSON output suitable for log aggregation pipelines.

    This replaces any existing root handlers with a single
    :class:`logging.StreamHandler`.

    In **debug** mode the handler uses the human-readable format::

        YYYY-MM-DD HH:MM:SS LEVEL    [module] message

    In **production** mode (``debug=False``) the handler uses
    :class:`JSONFormatter` which emits one JSON object per line.

    The :class:`PIIRedactionFilter` is attached to the handler so all log
    output -- regardless of which logger emits it -- passes through PII
    scrubbing before reaching the console.

    .. note::
        This function does **not** touch the audit file handler
        (``audit_logger`` in ``main.py``).  It configures the root logger
        only.
    """
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)

    # Build the handler
    handler = logging.StreamHandler()
    handler.setLevel(logging.DEBUG if debug else logging.INFO)

    if debug:
        formatter = logging.Formatter(
            fmt="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    else:
        formatter = JSONFormatter()

    handler.setFormatter(formatter)
    handler.addFilter(PIIRedactionFilter())

    # Replace existing root handlers (avoids duplicate output from
    # basicConfig or prior calls to setup_logging).
    root.handlers.clear()
    root.addHandler(handler)
