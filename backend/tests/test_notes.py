"""The example module's own rules. The permission and isolation tests for its endpoints come from the
ENDPOINTS table in test_policy.py."""

import pytest

from core.models import AuditLog
from notes import services
from notes.models import Note
from notifications.models import Notification

from .conftest import client_as
from .test_files import upload


@pytest.fixture
def note(users):
    return services.create_note(users["agent"], title="Printer", body="Call them on Monday")


def test_write_search_edit_and_delete(users, note):
    client = client_as(users["agent"])
    made = client.post("/api/notes", {"title": "  Pricing  ", "body": "Flat price"}, format="json")
    assert made.status_code == 201 and made.data["title"] == "Pricing" and made.data["can_edit"] is True
    assert [n["title"] for n in client.get("/api/notes?q=monday").data["results"]] == ["Printer"]
    url = f"/api/notes/{made.data['id']}"
    assert client.patch(url, {"body": "Per seat"}, format="json").data["body"] == "Per seat"
    assert client.delete(url).status_code == 204 and client.get(url).status_code == 404
    actions = AuditLog.objects.filter(action__startswith="notes.").values_list("action", flat=True)
    assert set(actions) == {"notes.created", "notes.updated", "notes.deleted"}
    assert client.post("/api/notes", {"title": ""}, format="json").status_code == 400


@pytest.mark.parametrize(
    "role,allowed",
    [("admin", True), ("supervisor", True), ("agent", False), ("sales_rep", False), ("viewer", False)],
)
def test_only_managers_and_above_change_someone_elses_note(users, note, make_user, role, allowed):
    person = make_user(users["agent"].org, role)
    client = client_as(person)
    url = f"/api/notes/{note.pk}"
    assert client.get(url).data["can_edit"] is allowed
    assert client.patch(url, {"title": "Changed"}, format="json").status_code == (200 if allowed else 403)
    assert client.delete(url).status_code == (204 if allowed else 403)


def test_pinning_tells_everyone_else_once(users, note):
    services.update_note(users["admin"], note, {"pinned": True})
    services.update_note(users["admin"], note, {"pinned": True, "title": "Printer!"})
    told = Notification.objects.filter(kind="note_shared")
    assert told.count() == len(users) - 1 and not told.filter(user=users["admin"]).exists()


def test_whoever_reads_a_note_can_download_its_file(users, stranger):
    file_id = upload(users["agent"], "plan.txt", b"the plan").data["id"]
    client = client_as(users["agent"])
    note = client.post("/api/notes", {"title": "Plan", "attachment": file_id}, format="json").data
    assert note["attachment"]["name"] == "plan.txt"
    url = f"/api/notes/{note['id']}/attachment"
    assert client_as(users["viewer"]).get(url).content == b"the plan"
    assert client_as(stranger).get(url).status_code == 404


def test_only_your_own_upload_can_be_attached(users, stranger):
    for other in (users["admin"], stranger):
        file_id = upload(other, "secret.txt", b"not yours").data["id"]
        response = client_as(users["agent"]).post(
            "/api/notes", {"title": "Steal", "attachment": file_id}, format="json"
        )
        assert response.status_code == 400
    assert not Note.everything.exists()


def test_dashboard_counts_the_organisation(users, note, stranger):
    tiles = {t["key"]: t["value"] for t in client_as(users["admin"]).get("/api/dashboard").data["tiles"]}
    assert tiles == {"people": len(users), "notes": 1, "my_notes": 0}
    viewer = client_as(users["viewer"]).get("/api/dashboard").data
    assert "people" not in {t["key"] for t in viewer["tiles"]}
    assert sum(p["y"] for p in viewer["charts"][0]["points"]) == 1
    assert {t["value"] for t in client_as(stranger).get("/api/dashboard").data["tiles"]} == {1, 0}
