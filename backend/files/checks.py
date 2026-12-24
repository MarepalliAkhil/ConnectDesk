"""What may be uploaded. The type is decided by the file's own first bytes, never by its name or by the
Content-Type the browser claims, and the extension must agree with it."""

import io
import re
import zipfile

from django.conf import settings
from rest_framework.exceptions import ValidationError

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# content type -> allowed extensions. Add a type here and a way to recognise it in detect().
ALLOWED = {
    "application/pdf": ("pdf",),
    "image/png": ("png",),
    "image/jpeg": ("jpg", "jpeg"),
    "image/webp": ("webp",),
    DOCX: ("docx",),
    XLSX: ("xlsx",),
    "text/plain": ("txt", "csv", "md"),
}
NAMES = "PDF, PNG, JPG, WebP, Word, Excel or plain text"


def _office(raw: bytes) -> str:
    try:
        names = set(zipfile.ZipFile(io.BytesIO(raw)).namelist())
    except zipfile.BadZipFile:
        return ""
    if any("vbaProject" in n for n in names):
        return ""  # macros
    if "word/document.xml" in names:
        return DOCX
    return XLSX if "xl/workbook.xml" in names else ""


def detect(raw: bytes) -> str:
    if raw.startswith(b"%PDF-"):
        return "application/pdf"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith(b"PK\x03\x04"):
        return _office(raw)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return ""
    return "" if re.search(r"[\x00-\x08\x0e-\x1f]", text) else "text/plain"


def clean_name(name: str) -> str:
    name = re.split(r"[\\/]", name or "")[-1]
    return re.sub(r"[^\w .()\-]", "_", name).strip(" .")[:200] or "file"


def check_upload(upload, *, field: str = "file", max_bytes: int | None = None) -> tuple[str, str, bytes]:
    """(name, content type, bytes) of an acceptable upload; otherwise a 400 that says what is wrong."""
    limit = max_bytes or settings.UPLOAD_MAX_BYTES
    if upload is None:
        raise ValidationError({field: "Choose a file."})
    if upload.size > limit:
        raise ValidationError({field: f"Files must be {limit // (1024 * 1024)} MB or smaller."})
    raw = upload.read(limit + 1)
    if not raw:
        raise ValidationError({field: "This file is empty."})
    if len(raw) > limit:
        raise ValidationError({field: f"Files must be {limit // (1024 * 1024)} MB or smaller."})
    name = clean_name(upload.name)
    content_type = detect(raw)
    extension = name.rpartition(".")[2].lower()
    if extension not in ALLOWED.get(content_type, ()):
        raise ValidationError({field: f"Upload a {NAMES} file whose content matches its name."})
    return name, content_type, raw
