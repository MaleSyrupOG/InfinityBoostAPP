"""Centralized logging configuration with PII redaction.

Provides :func:`setup_logging` which configures the root logger with a
consistent format and a :class:`PIIRedactionFilter` that scrubs sensitive
data (emails, IPs, tokens, credentials, Discord IDs and usernames, the values
in a database error) from log output before it reaches any handler.

In production (non-debug) mode, logs are emitted as single-line JSON
objects with ``timestamp``, ``level``, ``logger``, and ``message`` fields
for consumption by structured log aggregators (Loki, ELK, CloudWatch, etc.).
"""

import ipaddress
import json
import logging
import re
from datetime import datetime, timezone
from typing import Callable


def _hide_ipv6(found: re.Match[str]) -> str:
    """An hour or a MAC address has colons too, so whether it is an address is asked and not guessed. A word before it ("ip:") and what comes
    after it stay: a port, or the colon or the full stop of the sentence. "::" alone is of nobody."""
    text = found[0]
    for start in (0, text.index(":") + 1):
        for end in (len(text), len(text.removesuffix(".")), text.rindex(":")):
            try:
                if text[start:end] != "::" and ipaddress.ip_address(text[start:end]):
                    return f"{text[:start]}[REDACTED_IP]{text[end:]}"
            except ValueError:
                pass
    return text


def _hide_email(found: re.Match[str]) -> str:
    return "[REDACTED_EMAIL]" if found[1] else found[0]


def _hide_argument(found: re.Match[str]) -> str:
    return f"{found[1]}: [REDACTED]" if found[2] else found[0]


DISCORD_ID = re.compile(r"(?<!\d)\d{17,20}(?!\d)")

# ---------------------------------------------------------------------------
# PII patterns: each entry is (compiled regex, replacement string, or what gives it).
#
# Order matters -- more specific patterns should appear first so they are
# applied before broader ones can partially match.
#
# A text can have any length, and come from anybody. No pattern looks at the
# same letters from each of them: one that goes on until something comes takes
# all of it at once ("++"), also when what had to come does not. Then its
# function gives it back as it was.
# ---------------------------------------------------------------------------

PII_PATTERNS: list[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    # PostgreSQL repeats the values it refused in the DETAIL of an error: "Key (discord_id)=(...) already
    # exists" or the whole row. A value can have several lines, so it ends where the next part starts:
    # what is not one of them is taken out too. The "|" are of an exception inside a group.
    (
        re.compile(
            r"(DETAIL:\s).*?"
            r"(?=\n[ |]*(?:HINT:|\[SQL|\(Background on this error|The above exception|During handling|\+-)|\Z)",
            re.DOTALL,
        ),
        r"\1[REDACTED]",
    ),
    # The driver does the same with a value that does not fit in its column, before it is sent.
    (re.compile(r"(invalid input for query argument \$\d[^:\n]*+)(: .*)?"), _hide_argument),
    # Bearer tokens -- "Bearer <base64-ish>"
    (
        re.compile(r"Bearer\s+[A-Za-z0-9\-_\.]+", re.IGNORECASE),
        "Bearer [REDACTED_TOKEN]",
    ),
    # Key/value assignments: password=..., secret=..., token=..., api_key=..., and the signature of a private link
    # Matches key=value (unquoted), key="value", key='value'
    (
        re.compile(
            r"""(?i)(password|secret|token|api_key|signature)\s*[=:]\s*(['"]?)([^\s'"]+)\2""",
        ),
        r"\1=[REDACTED]",
    ),
    # Email addresses
    (re.compile(r"[a-zA-Z0-9_.+-]++(@[a-zA-Z0-9-]++\.[a-zA-Z0-9-.]++)?"), _hide_email),
    # IPv6 addresses, before the others: the end of one can be written as an IPv4 one
    (re.compile(r"(?<![\w:.])(?:\w+:)?[0-9A-Fa-f]*:[0-9A-Fa-f]*:[0-9A-Fa-f:.]*(?!\w)"), _hide_ipv6),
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
    # Discord IDs. An account of the website has an id of its own, which says who it is only here
    (DISCORD_ID, "[REDACTED_ID]"),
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


LONGEST_PATH = 200


def short_path(path: str) -> str:
    """The path of a request for a log: whoever asks chooses how long it is."""
    return path if len(path) <= LONGEST_PATH else f"{path[:LONGEST_PATH]}…"


def _redact(text: str) -> str:
    """Apply all PII patterns to *text* and return the redacted result."""
    for pattern, replacement in PII_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _redact_value(value: object) -> object:
    # An exception is only text once it is written, and "%s" with one is how most errors are logged.
    return _redact(str(value)) if isinstance(value, (str, BaseException)) else value


def redact_exception(record: logging.LogRecord) -> bool:
    """Logging filter that scrubs PII from the traceback of a record.

    Every formatter writes ``record.exc_text`` when it is there instead of
    formatting ``record.exc_info`` again.
    """
    if record.exc_info and record.exc_info[1] is not None:
        record.exc_text = _redact(record.exc_text or logging.Formatter().formatException(record.exc_info))
    return True


def redact_request(record: logging.LogRecord) -> bool:
    """Logging filter for the requests that Uvicorn writes: what was asked, and not with what. After the "?" there are codes to sign in, the
    signature of a private file, what somebody searched and why somebody was banned. In some paths there is a Discord ID. Each part has a length."""
    if isinstance(record.args, tuple):
        record.args = tuple(
            short_path(DISCORD_ID.sub("[REDACTED_ID]", re.sub(r"\?.*", "?[REDACTED]", value))) if isinstance(value, str) else value
            for value in record.args
        )
    return True


# What Uvicorn writes of a live connection that it refuses: whose it was, and two lines with nothing of it. The last one is of any connection
OF_A_REFUSED_ONE = ('%s - "WebSocket %s" 403', "connection rejected (%d %s)", "connection closed")


def leave_out_refused(record: logging.LogRecord) -> bool:
    """Logging filter for the live connections that are refused: somebody who opens one after the other would fill the log. websocket.py says how
    many there are of its path. One of any other path is still written, with whose it was: a proxy can send them to the wrong one."""
    if record.levelno > logging.INFO or record.msg not in OF_A_REFUSED_ONE:
        return True
    return record.msg == OF_A_REFUSED_ONE[0] and not str(record.args[1]).startswith("/ws/orders")


class PIIRedactionFilter(logging.Filter):
    """Logging filter that scrubs PII from log records in-place.

    Applies :data:`PII_PATTERNS` to ``record.msg`` (for literal strings
    passed to ``logger.info("text")``), to ``record.args`` (for
    ``logger.info("User %s", email)``-style calls where PII lands in the
    args tuple rather than the message template) and to the traceback.

    Always returns ``True`` -- this filter modifies records, it never
    drops them.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        # Redact the message template itself, or the exception that was logged as the message
        record.msg = _redact_value(record.msg)

        # Redact positional args (used with %-formatting)
        if record.args is not None:
            if isinstance(record.args, dict):
                record.args = {k: _redact_value(v) for k, v in record.args.items()}
            elif isinstance(record.args, (tuple, list)):
                record.args = tuple(_redact_value(a) for a in record.args)
        return redact_exception(record)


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
            log_entry["exception"] = record.exc_text or self.formatException(record.exc_info)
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

    Uvicorn writes the exceptions that no route caught with a handler of its
    own, so its logger gets :func:`redact_exception`. Its other messages,
    like the address it listens on, stay as they are. The one with the
    requests gets :func:`redact_request`, and so does the first one, which
    writes the live connections, without the ones that are refused.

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

    for one in (redact_exception, leave_out_refused):
        logging.getLogger("uvicorn.error").addFilter(one)
    for name in ("uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).addFilter(redact_request)
