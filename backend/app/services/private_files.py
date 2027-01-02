"""Uploaded files that are not for everybody: the screenshots of an order and the evidence of a dispute.

An <img>, a link and the bot cannot send the session of the web. The API gives whoever may see a file a link signed
with the secret of the app, and nothing else opens it. The link ends soon: who loses the order loses its files too.
"""
import hashlib
import hmac
import re
import time
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse

from app.config import get_settings

UPLOADS = Path("/app/uploads")

# A link lasts from one to two of these. In between it is the same one: a list that is read again does not make the
# page load all of its pictures again.
STEP_SECONDS = 5 * 60

_NAME = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.\w{1,10}")


def _signature(path: str, expires: str) -> str:
    # The words before the path keep it from being the signature of anything else that this secret signs.
    return hmac.new(
        get_settings().secret_key.encode(), f"private file:{path}:{expires}".encode(), hashlib.sha256,
    ).hexdigest()


def signed(path: str) -> str:
    """The link that opens this file for a while. Ask first whether they may see it. Never log it."""
    expires = str((int(time.time()) // STEP_SECONDS + 2) * STEP_SECONDS)
    return f"{path}?expires={expires}&signature={_signature(path, expires)}"


def read_signed(kind: str, name: str, expires: str, signature: str) -> FileResponse:
    """The file of a link, or the refusal. It does not say whether the file exists to who has no right link."""
    right = hmac.compare_digest(_signature(f"/uploads/{kind}/{name}", expires).encode(), signature.encode())
    if not right or int(expires) <= time.time():
        raise HTTPException(status_code=403, detail="This link has ended. Open the page again to get a new one")
    path = UPLOADS / kind / name
    if not _NAME.fullmatch(name) or not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path)
