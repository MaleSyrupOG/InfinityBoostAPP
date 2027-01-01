"""Global exception handlers, error type taxonomy, and validation helpers.

Provides structured JSON error responses for all unhandled exceptions.
Every error response includes both the new ``error`` envelope and a
top-level ``detail`` field for backward compatibility with the existing
frontend error handling (``error.response?.data?.detail``).
"""

import logging
import re
import uuid
from enum import Enum
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import ConnectionError as RedisIsNotThere, TimeoutError as RedisIsSlow
from sqlalchemy.exc import IntegrityError
from starlette.requests import Request

from app.logging_config import short_path

logger = logging.getLogger(__name__)


class ErrorType(str, Enum):
    """Canonical error type taxonomy used in structured error responses."""

    VALIDATION_ERROR = "validation_error"
    AUTHENTICATION_ERROR = "authentication_error"
    AUTHORIZATION_ERROR = "authorization_error"
    NOT_FOUND = "not_found"
    RATE_LIMITED = "rate_limited"
    CONFLICT = "conflict"
    BAD_REQUEST = "bad_request"
    INTERNAL_ERROR = "internal_error"
    SERVICE_UNAVAILABLE = "service_unavailable"


STATUS_TO_TYPE: dict[int, str] = {
    400: ErrorType.BAD_REQUEST,
    401: ErrorType.AUTHENTICATION_ERROR,
    403: ErrorType.AUTHORIZATION_ERROR,
    404: ErrorType.NOT_FOUND,
    408: ErrorType.BAD_REQUEST,
    409: ErrorType.CONFLICT,
    413: ErrorType.BAD_REQUEST,
    422: ErrorType.VALIDATION_ERROR,
    429: ErrorType.RATE_LIMITED,
    500: ErrorType.INTERNAL_ERROR,
    503: ErrorType.SERVICE_UNAVAILABLE,
}


def _build_error_body(
    error_type: str,
    message: str,
    fields: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Build the standard error response body.

    Returns a dict with both the ``error`` envelope (new format) and a
    top-level ``detail`` field (legacy format) so the frontend continues
    working without changes.
    """
    error_obj: dict[str, Any] = {
        "type": error_type,
        "message": message,
    }
    if fields is not None:
        error_obj["fields"] = fields

    return {
        "error": error_obj,
        "detail": message,
    }


def as_answer(exc: HTTPException) -> JSONResponse:
    """What somebody reads of a refusal, wherever it is raised."""
    error_type = STATUS_TO_TYPE.get(exc.status_code, ErrorType.INTERNAL_ERROR)
    detail_msg = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    body = _build_error_body(error_type, detail_msg)
    # Preserve original detail for complex (non-string) details used by
    # validation-style HTTPExceptions raised manually in routers.
    body["detail"] = exc.detail
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


FOREIGN_KEY_VIOLATION = "23503"  # of PostgreSQL
_IS_NOT_THERE = re.compile(r'is not present in table "(\w+)"')
_STILL_USED = re.compile(r'is still referenced from table "(\w+)"')
_ONE_OF = {"users": "User", "sla_configs": "Time limits", "api_partners": "Partner"}


def why_not_saved(error: IntegrityError) -> HTTPException | None:
    """An id of something that does not exist, or a deletion of something that is still used, as an answer. None: any other rule
    of the database, which is a fault of ours.

    Only the names of the tables are read from its text: the values are of somebody.
    """
    if getattr(error.orig, "sqlstate", None) != FOREIGN_KEY_VIOLATION:
        return None
    text = str(getattr(error.orig.__cause__, "detail", "") or error.orig)
    if used := _STILL_USED.search(text):
        return HTTPException(409, f"It cannot be deleted: something else still uses it ({used[1].replace('_', ' ')})")
    missing = _IS_NOT_THERE.search(text)
    table = missing[1] if missing else "something"
    name = _ONE_OF.get(table, table.removesuffix("s").replace("_", " ").capitalize())
    return HTTPException(404, f"{name} not found")


# Of a request with many wrong values: nobody reads more, and whoever writes one on purpose can put thousands in it.
MOST_REASONS = 20

# Redis has the sessions, and which ones ended: without it nobody can be let in
NO_SESSIONS = "We cannot check who is signed in right now. Nothing is lost: try again in a minute"


def _in_plain_words(error: dict[str, Any]) -> dict[str, Any]:
    """A list that is too long, as one of our own rules, which the web and Discord show as they are: with its name, because a form has several."""
    said = error.get("ctx") or {}
    if error.get("type") != "too_long" or not said.get("actual_length"):
        return error
    names = [part.replace("_", " ") for part in error["loc"][1:] if isinstance(part, str)]
    return {
        **error, "type": "value_error",
        "msg": f"Value error, Too many {names[-1] if names else 'at once'}: {said['actual_length']:,}, and {said['max_length']:,} is the most",
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application.

    Handlers:
        * ``HTTPException`` -- maps status code to error type via
          :data:`STATUS_TO_TYPE` and returns a structured JSON body.
        * ``RequestValidationError`` -- returns 422 with per-field error
          details, of the first ones.
        * ``IntegrityError`` -- an id that a route did not check and does not
          exist is a 404 with its name (see :func:`why_not_saved`).
        * Redis does not answer -- a 503 that asks to wait.
        * ``Exception`` (catch-all) -- logs the full traceback and returns
          a generic 500 with no internal details exposed.
    """

    @app.exception_handler(HTTPException)
    async def http_exception_handler(
        request: Request, exc: HTTPException
    ) -> JSONResponse:
        return as_answer(exc)

    @app.exception_handler(IntegrityError)
    async def missing_id_handler(request: Request, exc: IntegrityError) -> JSONResponse:
        refusal = why_not_saved(exc)
        if refusal is None:
            raise exc
        logger.warning("%s %s: %s", request.method, short_path(request.url.path), refusal.detail)
        return await http_exception_handler(request, refusal)

    @app.exception_handler(RedisIsNotThere)
    @app.exception_handler(RedisIsSlow)
    async def no_redis_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Redis does not answer, so %s %s had to wait: %s", request.method, request.url.path, type(exc).__name__)
        return await http_exception_handler(request, HTTPException(503, NO_SESSIONS, headers={"Retry-After": "60"}))

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields: list[dict[str, str]] = []
        errors = [_in_plain_words(err) for err in exc.errors()[:MOST_REASONS]]
        for err in errors:
            loc = err.get("loc", ())
            # Build a dot-separated field path, skipping the first element
            # (which is usually "body", "query", or "path").
            field_path = ".".join(str(part) for part in loc[1:]) if len(loc) > 1 else ".".join(str(part) for part in loc)
            fields.append({
                "field": field_path,
                "message": err.get("msg", "Invalid value"),
            })

        body = _build_error_body(
            ErrorType.VALIDATION_ERROR,
            "Validation failed",
            fields=fields,
        )
        # Legacy detail: sanitized error list for backward compatibility.
        # Pydantic v2 errors() may contain non-serializable objects (e.g.
        # ValueError instances in the 'ctx' dict, or bytes in 'input', which
        # repeats what was sent), so we strip those keys to guarantee JSON
        # serializability.
        sanitized_errors = []
        for err in errors:
            sanitized = {k: v for k, v in err.items() if k not in ("ctx", "input")}
            sanitized_errors.append(sanitized)
        body["detail"] = sanitized_errors
        return JSONResponse(status_code=422, content=body)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        error_id = uuid.uuid4().hex[:12]
        logger.error(
            "Unhandled exception [%s] on %s %s: %s",
            error_id,
            request.method,
            short_path(request.url.path),
            exc,
            exc_info=True,
        )
        # Include error_id so support can correlate client reports with server logs.
        # Expose exception class name (safe) but never the message (may leak internals).
        exc_category = type(exc).__name__
        body = _build_error_body(
            ErrorType.INTERNAL_ERROR,
            f"Internal server error ({exc_category})",
        )
        body["error"]["error_id"] = error_id
        return JSONResponse(status_code=500, content=body)


def validate_enum(value: str, enum_class: type, field_name: str) -> Any:
    """Validate that *value* is a valid member of *enum_class*.

    Returns the enum member on success.  Raises :class:`HTTPException`
    with status 422 and a descriptive message listing valid values on
    failure.

    Usage::

        status = validate_enum(raw_status, OrderStatus, "status")
    """
    try:
        return enum_class(value)
    except (ValueError, KeyError):
        valid = ", ".join(e.value for e in enum_class)
        raise HTTPException(
            status_code=422,
            detail=f"Invalid {field_name} '{value}'. Valid values: {valid}",
        )
