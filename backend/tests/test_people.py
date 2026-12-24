"""Members and invites: who may change whom, and links that work once."""

import re
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from core.models import AuditLog
from notifications.models import EmailOutbox, Notification
from orgs.models import Invite, Membership

from .conftest import PASSWORD, client_as, sign_in


def member(user):
    return Membership.objects.get(user=user, org=user.org)


def change(actor, target, **data):
    return client_as(actor).patch(f"/api/members/{member(target).pk}", data, format="json")


def test_an_admin_changes_a_role_and_the_person_hears_about_it(users):
    assert change(users["admin"], users["viewer"], role="manager").data["role"] == "manager"
    entry = AuditLog.objects.get(action="members.update")
    assert entry.actor == users["admin"] and entry.meta["role"] == ["viewer", "manager"]
    assert Notification.objects.filter(user=users["viewer"], kind="role_changed").exists()


def test_nobody_reaches_above_their_own_role(users):
    assert change(users["admin"], users["owner"], role="viewer").status_code == 403
    assert change(users["admin"], users["owner"], is_active=False).status_code == 403
    assert change(users["admin"], users["member"], role="owner").status_code == 403
    assert change(users["manager"], users["viewer"], role="member").status_code == 403
    assert change(users["owner"], users["admin"], role="nonsense").status_code == 400
    sent = client_as(users["admin"]).post("/api/invites", {"email": "new@test.example", "role": "owner"})
    assert sent.status_code == 403


def test_nobody_changes_themselves_and_an_owner_always_remains(users):
    owner, admin = users["owner"], users["admin"]
    assert change(owner, owner, role="viewer").status_code == 400
    assert change(owner, admin, role="owner").status_code == 200
    admin.forget_membership()
    assert change(admin, owner, is_active=False).status_code == 200  # another owner is left: themselves
    assert Membership.objects.filter(org=admin.org, role="owner", is_active=True).count() == 1


def test_removed_access_ends_at_once_and_can_be_restored(users):
    browser = sign_in(users["member"])
    assert change(users["owner"], users["member"], is_active=False).status_code == 200
    assert browser.get("/api/notes").status_code == 401
    assert (
        client_as(users["owner"])
        .patch(f"/api/members/{Membership.objects.get(user=users['member']).pk}", {"is_active": True})
        .status_code
        == 200
    )
    assert browser.get("/api/notes").status_code == 200


# ---------------------------------------------------------------- invites
def send_invite(actor, email="new@test.example", **data) -> str:
    response = client_as(actor).post("/api/invites", {"email": email, **data}, format="json")
    assert response.status_code == 201, response.data
    return re.search(r"token=(\S+)", EmailOutbox.objects.filter(kind="invite")[0].body).group(1)


def accept(token, **data):
    body = {"token": token, "password": PASSWORD, **data}
    return APIClient().post("/api/auth/invite/accept", body, format="json")


def test_a_new_person_accepts_an_invite(users):
    token = send_invite(users["admin"], role="manager")
    assert Invite.objects.get().token_hash != token
    info = APIClient().get(f"/api/auth/invite?token={token}").data
    assert info["organisation"] == "First Org" and info["has_account"] is False
    assert accept(token).status_code == 400  # a name is needed
    assert accept(token, full_name="New Person", password="short").status_code == 400
    response = accept(token, full_name="New Person")
    assert response.status_code == 201 and response.data["user"]["role"] == "manager"
    assert accept(token, full_name="Again").status_code == 400  # once only
    assert APIClient().get(f"/api/auth/invite?token={token}").data == {"status": "invalid"}


def test_someone_with_an_account_joins_with_their_own_password(users, stranger):
    token = send_invite(users["owner"], email=stranger.email)
    assert accept(token, password="not-theirs-at-all").status_code == 401
    response = accept(token)
    assert response.status_code == 201
    assert response.data["user"]["org"]["name"] == "First Org" and response.data["user"]["org_count"] == 2
    assert User.objects.filter(email=stranger.email).count() == 1


def test_sending_again_replaces_the_link_and_cancelling_or_waiting_ends_it(users):
    first = send_invite(users["owner"])
    second = send_invite(users["owner"])
    assert Invite.objects.count() == 1
    assert accept(first, full_name="New Person").status_code == 400
    Invite.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert accept(second, full_name="New Person").status_code == 400
    third = send_invite(users["owner"])
    row = Invite.objects.get()
    assert client_as(users["admin"]).delete(f"/api/invites/{row.pk}").status_code == 204
    assert accept(third, full_name="New Person").status_code == 400


def test_who_cannot_be_invited(users):
    client = client_as(users["owner"])
    for email in (users["member"].email, "someone@demo.example", "not-an-address"):
        assert client.post("/api/invites", {"email": email}, format="json").status_code == 400


def test_the_email_log_never_shows_an_invite_link(users):
    token = send_invite(users["owner"], role="owner")
    page = client_as(users["admin"]).get("/api/outbox").content.decode()
    assert "new@test.example" in page and token not in page


@pytest.mark.parametrize("path", ["members", "invites"])
def test_lists_are_paged(users, path):
    assert set(client_as(users["owner"]).get(f"/api/{path}").data) >= {"results", "next", "previous"}
