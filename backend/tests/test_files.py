import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from files.checks import DOCX, detect
from files.models import StoredFile

from .conftest import PNG, client_as


def office(*names) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name in names:
            z.writestr(name, "x")
    return buffer.getvalue()


def upload(user, name, content, content_type="application/octet-stream"):
    file = SimpleUploadedFile(name, content, content_type=content_type)
    return client_as(user).post("/api/files", {"file": file}, format="multipart")


@pytest.mark.parametrize(
    "name,content",
    [
        ("a.pdf", b"%PDF-1.7 hello"),
        ("photo.PNG", PNG),
        ("b.jpeg", b"\xff\xd8\xff\xe0 data"),
        ("c.docx", office("word/document.xml")),
        ("d.csv", b"name,phone\nAsha,1"),
    ],
)
def test_allowed_types(users, name, content):
    assert upload(users["member"], name, content).status_code == 201


@pytest.mark.parametrize(
    "name,content",
    [
        ("evil.pdf", b"MZ\x90\x00 program"),
        ("page.html", b"<script>alert(1)</script>"),
        ("fake.png", b"%PDF-1.7"),
        ("macro.docx", office("word/document.xml", "word/vbaProject.bin")),
        ("noextension", b"text"),
        ("empty.txt", b""),
    ],
)
def test_refused_types_whatever_the_browser_claims(users, name, content):
    response = upload(users["member"], name, content, "image/png")
    assert response.status_code == 400 and "file" in response.data


def test_size_limit(users, settings):
    settings.UPLOAD_MAX_BYTES = 1024
    assert upload(users["member"], "a.txt", b"x" * 1024).status_code == 201
    assert upload(users["member"], "a.txt", b"x" * 1025).status_code == 400
    assert client_as(users["member"]).post("/api/files", {}).status_code == 400


def test_files_are_encrypted_named_safely_and_always_downloaded(users):
    file_id = upload(users["member"], '../../we"ird.txt', b"very private words").data["id"]
    row = StoredFile.everything.get(pk=file_id)
    assert b"private" not in bytes(row.data) and "/" not in row.original_name
    response = client_as(users["member"]).get(f"/api/files/{file_id}")
    assert response.content == b"very private words"
    assert response["Content-Disposition"].startswith("attachment;")
    assert response["X-Content-Type-Options"] == "nosniff"


def test_only_the_uploader_reaches_a_file(users):
    file_id = upload(users["member"], "a.txt", b"mine").data["id"]
    for role in ("owner", "admin", "manager", "viewer"):
        assert client_as(users[role]).get(f"/api/files/{file_id}").status_code == 404
    assert client_as(users["member"]).delete(f"/api/files/{file_id}").status_code == 204


def test_detect_does_not_trust_a_zip():
    assert detect(office("word/document.xml")) == DOCX
    assert detect(office("anything.exe")) == "" and detect(b"PK\x03\x04broken") == ""
