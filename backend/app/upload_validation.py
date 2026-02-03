"""Centralized file upload validation using magic byte detection.

File uploads are validated by inspecting the actual binary content (magic bytes)
of the uploaded file, not client-provided Content-Type headers or file extensions.
Headers and extensions are trivially forged by attackers and provide no security
guarantee about file contents. Magic byte inspection reads the file's binary
signature to determine its true type regardless of what the client claims.

This module uses the ``filetype`` library for magic byte detection and exposes
two validators:

* ``validate_image_upload`` -- for endpoints that accept only images (JPEG,
  PNG, GIF, WebP) with a 5 MB limit.
* ``validate_evidence_upload`` -- for dispute evidence that also accepts PDF,
  MP4, and WebM with a 10 MB limit.

Both raise ``ValueError`` with a generic message on rejection to avoid
leaking the server's allowlist to potential attackers.
"""

from __future__ import annotations

import filetype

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
    "video/mp4": "mp4",
    "video/webm": "webm",
}

MAX_EVIDENCE_SIZE: int = 10 * 1024 * 1024  # 10 MB

# ---------------------------------------------------------------------------
# Generic rejection message -- intentionally reveals nothing about the
# server's allowlist so attackers cannot narrow their probing strategy.
# ---------------------------------------------------------------------------

GENERIC_REJECTION: str = "Upload failed. Please try a different file."


def validate_image_upload(content: bytes) -> str:
    """Validate an image upload by inspecting magic bytes.

    Parameters
    ----------
    content:
        Raw bytes of the uploaded file.

    Returns
    -------
    str
        Canonical file extension to use when saving the file (e.g. ``"jpg"``).

    Raises
    ------
    ValueError
        If the file exceeds *MAX_IMAGE_SIZE* or its magic bytes do not match
        any entry in *ALLOWED_IMAGE_TYPES*.
    """
    if len(content) > MAX_IMAGE_SIZE:
        raise ValueError(GENERIC_REJECTION)

    kind = filetype.guess(content)
    if kind is None or kind.mime not in ALLOWED_IMAGE_TYPES:
        raise ValueError(GENERIC_REJECTION)

    return ALLOWED_IMAGE_TYPES[kind.mime]


def validate_evidence_upload(content: bytes) -> tuple[str, str]:
    """Validate a dispute evidence upload by inspecting magic bytes.

    Accepts a broader set of types than image-only uploads: images, PDF
    documents, and video files.

    Parameters
    ----------
    content:
        Raw bytes of the uploaded file.

    Returns
    -------
    tuple[str, str]
        A ``(extension, file_type)`` pair where *extension* is the canonical
        file extension (e.g. ``"pdf"``) and *file_type* is a category string:
        ``"image"``, ``"video"``, or ``"document"``.

    Raises
    ------
    ValueError
        If the file exceeds *MAX_EVIDENCE_SIZE* or its magic bytes do not
        match any entry in *ALLOWED_EVIDENCE_TYPES*.
    """
    if len(content) > MAX_EVIDENCE_SIZE:
        raise ValueError(GENERIC_REJECTION)

    kind = filetype.guess(content)
    if kind is None or kind.mime not in ALLOWED_EVIDENCE_TYPES:
        raise ValueError(GENERIC_REJECTION)

    ext = ALLOWED_EVIDENCE_TYPES[kind.mime]

    if kind.mime.startswith("image/"):
        file_type = "image"
    elif kind.mime.startswith("video/"):
        file_type = "video"
    else:
        file_type = "document"

    return ext, file_type
