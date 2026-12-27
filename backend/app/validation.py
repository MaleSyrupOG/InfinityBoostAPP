"""Centralized input validation utilities.

All user-facing validators live here to avoid duplication across schema files.
"""
import html
import json
import re
from datetime import datetime, timezone
from typing import Annotated
from urllib.parse import urlparse

from pydantic import AfterValidator


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


# A time that somebody sends to be stored: it can have a zone, and the database only takes UTC without one.
UtcDateTime = Annotated[datetime, AfterValidator(_to_utc)]


def sanitize_string(value: str, max_length: int = 500) -> str:
    """Sanitize string input: HTML-escape and trim to max_length."""
    if not value:
        return value
    sanitized = html.escape(value.strip())
    return sanitized[:max_length]


def validate_wow_name(value: str) -> str:
    """Validate WoW character/realm names (letters, digits, spaces, apostrophes, hyphens, underscores, accented chars)."""
    if not value:
        return value
    sanitized = value.strip()
    if len(sanitized) < 2:
        raise ValueError("Name is too short (min 2 characters)")
    if not re.match(r"^[a-zA-Z0-9\s'\-_àáâãäåæçèéêëìíîïðñòóôõöøùúûüýþÿ]+$", sanitized):
        raise ValueError("Name contains invalid characters")
    if len(sanitized) > 50:
        raise ValueError("Name is too long (max 50 characters)")
    return sanitized


def validate_discord_id(value: str) -> str:
    """Validate a Discord snowflake ID: digits only, 17-20 characters."""
    if not value:
        return value
    stripped = value.strip()
    if not re.match(r"^\d{17,20}$", stripped):
        raise ValueError("Invalid Discord ID format (must be 17-20 digits)")
    return stripped


def validate_url(value: str, allowed_domains: list[str] | None = None) -> str:
    """Validate a URL via urlparse and optional domain whitelist."""
    if not value:
        return value
    stripped = value.strip()
    parsed = urlparse(stripped)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("URL must use http or https scheme")
    if not parsed.netloc:
        raise ValueError("URL must include a valid hostname")
    if allowed_domains:
        hostname = parsed.hostname or ""
        if not any(hostname == d or hostname.endswith(f".{d}") for d in allowed_domains):
            raise ValueError(f"URL domain must be one of: {', '.join(allowed_domains)}")
    return stripped


def validate_dict_size(value: dict | None, max_bytes: int = 10240) -> dict | None:
    """Validate that a dict's JSON serialization does not exceed max_bytes."""
    if value is None:
        return value
    serialized = json.dumps(value, separators=(",", ":"))
    if len(serialized.encode("utf-8")) > max_bytes:
        raise ValueError(f"Data too large (max {max_bytes} bytes)")
    return value
