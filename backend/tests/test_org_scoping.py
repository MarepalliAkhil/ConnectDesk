"""Multi-tenancy: a query without an organisation is an error, and nothing crosses between two."""

import re
from pathlib import Path

import pytest
from django.apps import apps
from django.conf import settings
from django.db import models

from core.audit import audit
from notes.models import Note
from notifications.services import notify, queue_email, visible_notifications
from orgs.models import Organisation
from orgs.scoping import OrgModel, UnscopedQuery
from orgs.services import join

from .conftest import client_as

# The only files that may look across organisations, and why.
MAY_CROSS = {
    "orgs/scoping.py": "defines it",
    "ai/control.py": "the operator's budget covers every organisation",
    "ai/scheduled.py": "nightly clean-up",
    "calls/scheduled.py": "the cron job catches up every call centre",
    "sales/scheduled.py": "the cron job reminds every rep",
    "tickets/scheduled.py": "the cron job watches every organisation's deadlines",
    "inbox/public.py": "a public page finds its business by the key in its address",
    "inbox/services.py": "a chat visitor is known only by the secret of their chat",
    "tickets/services.py": "a survey link is known only by its secret",
}
# Models with an optional organisation: the row can be about an account or the system instead.
OPTIONAL = {"AuditLog", "Notification", "EmailOutbox"}
MEMBERSHIP = {"Membership", "Invite", "User"}


@pytest.mark.parametrize("call", [lambda m: m.all(), lambda m: m.filter(pk=1), lambda m: m.count()])
def test_a_query_without_an_organisation_is_an_error(db, call):
    with pytest.raises(UnscopedQuery):
        call(Note.objects)
    with pytest.raises(UnscopedQuery):
        Note.objects.for_org(None)


def test_rows_are_created_in_the_organisation_of_the_query(org, stranger):
    note = Note.objects.for_org(org).filter(pinned=False).create(title="Mine")
    assert note.org == org
    Note.objects.for_org(org).bulk_create([Note(title="Two"), Note(title="Three")])
    again, created = Note.objects.for_org(org).get_or_create(title="Mine")
    assert again == note and not created
    assert Note.objects.for_org(org).count() == 3 and Note.objects.for_org(stranger.org).count() == 0
    with pytest.raises(ValueError):
        Note.objects.for_org(org).create(title="Smuggled", org=stranger.org)
    with pytest.raises(ValueError):
        Note.objects.for_org(org).bulk_create([Note(title="Smuggled", org=stranger.org)])


def test_every_business_model_belongs_to_an_organisation():
    for model in apps.get_models():
        links = [f for f in model._meta.fields if isinstance(f, models.ForeignKey)]
        if (
            any(f.related_model is Organisation for f in links)
            and model.__name__ not in OPTIONAL | MEMBERSHIP
        ):
            assert issubclass(model, OrgModel), f"{model.__name__} should inherit orgs.scoping.OrgModel"


def test_only_the_listed_files_look_across_organisations():
    root = Path(settings.BASE_DIR)
    found = set()
    for path in root.rglob("*.py"):
        name = path.relative_to(root).as_posix()
        if name.split("/")[0] in ("tests", ".venv", "venv") or "/migrations/" in name:
            continue
        if re.search(r"\.everything\b", path.read_text(encoding="utf-8")):
            found.add(name)
    assert found <= set(MAY_CROSS), f"unlisted: {found - set(MAY_CROSS)}"


def test_lists_show_only_the_current_organisation(users, stranger):
    for user in (users["admin"], stranger):
        Note.objects.for_org(user.org).create(title=f"Of {user.org.name}", author=user)
        notify(user, kind="note_shared", title=f"In {user.org.name}")
        audit(None, "test.event", actor=user, where=user.org.name)
    for user, other in ((users["admin"], stranger), (stranger, users["admin"])):
        client = client_as(user)
        for path in ("notes", "notifications", "audit", "outbox", "members", "invites", "dashboard"):
            text = client.get(f"/api/{path}").content.decode()
            assert other.org.name not in text and other.email not in text, path
        assert f"Of {user.org.name}" in client.get("/api/notes").content.decode()


def test_one_person_in_two_organisations(users, stranger):
    person = users["agent"]
    first = person.org
    join(stranger.org, person, "viewer")
    client = client_as(person)
    assert client.get("/api/auth/me").data["user"]["role"] == "viewer"
    assert len(client.get("/api/org").data["results"]) == 2
    assert client.post("/api/notes", {"title": "x"}).status_code == 403
    assert client.post("/api/org/switch", {"org": str(first.pk)}, format="json").status_code == 200
    assert client.get("/api/auth/me").data["user"]["role"] == "agent"
    assert client.post("/api/notes", {"title": "x"}).status_code == 201


def test_switching_to_someone_elses_organisation_is_refused(users, stranger):
    client = client_as(users["admin"])
    assert client.post("/api/org/switch", {"org": str(stranger.org.pk)}, format="json").status_code == 400
    assert client.post("/api/org/switch", {}, format="json").status_code == 400


def test_a_page_left_open_on_another_organisation_cannot_write_into_this_one(users, stranger):
    client = client_as(users["admin"])
    stale = client.post("/api/notes", {"title": "x"}, HTTP_X_ORG=str(stranger.org.pk))
    assert stale.status_code == 409
    assert client.post("/api/notes", {"title": "x"}, HTTP_X_ORG=str(users["admin"].org.pk)).status_code == 201
    assert Note.everything.count() == 1


def test_notifications_and_emails_about_the_account_belong_to_no_organisation(users, stranger):
    person = users["agent"]
    notify(person, kind="note_shared", title="In the first")
    join(stranger.org, person, "agent")
    notify(person, org=None, kind="password_changed", title="About you")
    assert [n.title for n in visible_notifications(person)] == ["About you"]
    queue_email(to_email="a@test.example", kind="password_reset", subject="Secret", body="x")
    assert "Secret" not in client_as(users["admin"]).get("/api/outbox").content.decode()
