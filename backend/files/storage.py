"""File storage. Files are kept compressed and encrypted in PostgreSQL, because a free server's disk is
wiped on every restart. To move to object storage later, keep these two functions and change their insides."""

import hashlib
import zlib

from django.http import HttpResponse

from core.crypto import decrypt_bytes, encrypt_bytes

from .checks import check_upload
from .models import StoredFile


def _aad(stored: StoredFile) -> bytes:
    # Ties the ciphertext to this file in this organisation: a row copied elsewhere cannot be decrypted.
    return f"storedfile:{stored.org_id}:{stored.id}".encode()


def save_upload(user, upload, *, field: str = "file") -> StoredFile:
    """Check the upload (files/checks.py) and store it in the person's organisation."""
    name, content_type, raw = check_upload(upload, field=field)
    stored = StoredFile(
        org=user.org,
        owner=user,
        original_name=name,
        content_type=content_type,
        size_bytes=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
    )
    stored.data = encrypt_bytes(zlib.compress(raw, 6), aad=_aad(stored))
    stored.save()
    return stored


def read_file(stored: StoredFile) -> bytes:
    return zlib.decompress(decrypt_bytes(bytes(stored.data), aad=_aad(stored)))


def file_dict(stored: StoredFile | None) -> dict | None:
    if stored is None:
        return None
    return {
        "id": str(stored.id),
        "name": stored.original_name,
        "content_type": stored.content_type,
        "size_bytes": stored.size_bytes,
        "created_at": stored.created_at.isoformat(),
    }


def download_response(stored: StoredFile) -> HttpResponse:
    """Always an attachment: an uploaded file never runs or renders inside the product's own pages."""
    response = HttpResponse(read_file(stored), content_type=stored.content_type)
    name = stored.original_name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
