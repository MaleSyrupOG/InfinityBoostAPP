"""Centralized file upload validation using magic byte detection.

File uploads are validated by inspecting the actual binary content (magic bytes)
of the uploaded file, not client-provided Content-Type headers or file extensions.
Headers and extensions are trivially forged by attackers and provide no security
guarantee about file contents. Magic byte inspection reads the file's binary
signature to determine its true type regardless of what the client claims.

This module uses the ``filetype`` library for magic byte detection and exposes
two validators:

* ``validate_image_upload`` -- for endpoints that accept only images (JPEG,
  PNG, GIF, WebP) with a 5 MB limit, unless the endpoint has its own.
* ``validate_evidence_upload`` -- for dispute evidence that also accepts PDF,
  MP4, and WebM with a 10 MB limit.

Both raise ``ValueError`` with a generic message on rejection to avoid
leaking the server's allowlist to potential attackers. Only a picture that is
too large says so: whoever sends it can make it smaller.

They return what has to be saved: a picture comes back without what the phone
wrote in it (picture_notes.py).
"""

from __future__ import annotations

import filetype

from app.picture_notes import TooManyPixels, without_notes

# ---------------------------------------------------------------------------
# Image uploads (service images, order screenshots)
# ---------------------------------------------------------------------------

ALLOWED_IMAGE_TYPES: dict[str, str] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
}

MAX_IMAGE_SIZE: int = 5 * 1024 * 1024  # 5 MB

# ---------------------------------------------------------------------------
# Dispute evidence uploads (images + PDF + video)
# ---------------------------------------------------------------------------

ALLOWED_EVIDENCE_TYPES: dict[str, str] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "application/pdf": "pdf",
}

MAX_EVIDENCE_SIZE: int = 10 * 1024 * 1024  # 10 MB

# ---------------------------------------------------------------------------
# Generic rejection message -- intentionally reveals nothing about the
# server's allowlist so attackers cannot narrow their probing strategy.
# ---------------------------------------------------------------------------

GENERIC_REJECTION: str = "Upload failed. Please try a different file."


def _picture(content: bytes, mime: str) -> bytes:
    try:
        return without_notes(content, mime)
    except TooManyPixels:
        raise
    except ValueError:  # it only begins like a picture
        raise ValueError(GENERIC_REJECTION) from None


def why_no_picture(refused: ValueError) -> str:
    """For a route that only takes pictures: what whoever sends one reads."""
    return str(refused) if isinstance(refused, TooManyPixels) else "Invalid image format"


def validate_image_upload(content: bytes, max_size: int = MAX_IMAGE_SIZE) -> tuple[bytes, str]:
    """Validate an image upload by inspecting magic bytes.

    Parameters
    ----------
    content:
        Raw bytes of the uploaded file.
    max_size:
        The most that this endpoint takes.

    Returns
    -------
    tuple[bytes, str]
        What to save, and the canonical file extension for it (e.g. ``"jpg"``).

    Raises
    ------
    ValueError
        If the file exceeds *max_size*, its magic bytes do not match
        any entry in *ALLOWED_IMAGE_TYPES* or there is no picture after them.
    """
    if len(content) > max_size:
        raise ValueError(GENERIC_REJECTION)

    kind = filetype.guess(content)
    if kind is None or kind.mime not in ALLOWED_IMAGE_TYPES:
        raise ValueError(GENERIC_REJECTION)

    return _picture(content, kind.mime), ALLOWED_IMAGE_TYPES[kind.mime]


def validate_evidence_upload(content: bytes) -> tuple[bytes, str, str]:
    """Validate a dispute evidence upload by inspecting magic bytes.

    Accepts a broader set of types than image-only uploads: images and PDF
    documents.

    Parameters
    ----------
    content:
        Raw bytes of the uploaded file.

    Returns
    -------
    tuple[bytes, str, str]
        What to save, the canonical file extension for it (e.g. ``"pdf"``) and
        a category string: ``"image"`` or ``"document"``.

    Raises
    ------
    ValueError
        If the file exceeds *MAX_EVIDENCE_SIZE*, its magic bytes do not
        match any entry in *ALLOWED_EVIDENCE_TYPES* or it is a picture
        with nothing after them.
    """
    if len(content) > MAX_EVIDENCE_SIZE:
        raise ValueError(GENERIC_REJECTION)

    kind = filetype.guess(content)
    if kind is None or kind.mime not in ALLOWED_EVIDENCE_TYPES:
        raise ValueError(GENERIC_REJECTION)

    ext = ALLOWED_EVIDENCE_TYPES[kind.mime]

    if kind.mime.startswith("image/"):
        file_type = "image"
        content = _picture(content, kind.mime)
    else:
        file_type = "document"

    return content, ext, file_type
