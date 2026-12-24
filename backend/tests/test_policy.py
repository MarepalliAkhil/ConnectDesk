"""Every endpoint against every role, driven by shared/policy.json (see policy_helper.py)."""

import copy
import json

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import SimpleUploadedFile

from ai.tools import create_proposal
from contacts.models import Company
from core import policy, product
from core.policy import allowed_principals, load_policy
from core.views import PolicyAPIView
from files.storage import save_upload
from inbox.models import CannedResponse
from notes.models import Note
from notifications.models import EmailOutbox
from orgs.models import Membership
from orgs.services import invite
from tickets.services import ticket_from_form

from .conftest import ROLES, client_as, fake_request
from .policy_helper import PRINCIPALS, E, check, check_isolation, routed_actions

ENDPOINTS = [
    E("system.ping", "get", "/api/ping"),
    E("system.tick", "post", "/api/internal/tick"),
    E("system.nightly", "post", "/api/internal/nightly"),
    E("seo.robots", "get", "/robots.txt"),
    E("auth.csrf", "get", "/api/auth/csrf"),
    E("auth.register", "post", "/api/auth/register"),
    E("auth.login", "post", "/api/auth/login"),
    E("auth.logout", "post", "/api/auth/logout"),
    E("auth.refresh", "post", "/api/auth/refresh"),
    E("auth.me", "get", "/api/auth/me"),
    E("auth.demo_login", "post", "/api/auth/demo-login"),
    E("auth.password_reset", "post", "/api/auth/password-reset"),
    E("auth.password_reset_check", "get", "/api/auth/password-reset/check"),
    E("auth.password_reset_confirm", "post", "/api/auth/password-reset/confirm"),
    E("invites.check", "get", "/api/auth/invite"),
    E("invites.accept", "post", "/api/auth/invite/accept"),
    E("demo.config", "get", "/api/demo/config"),
    E("platform.demo_status", "get", "/api/platform/demo-data"),
    E("platform.demo_reset", "post", "/api/platform/demo-data"),
    E("profile.read", "get", "/api/profile"),
    E("profile.update", "patch", "/api/profile"),
    E("profile.password", "post", "/api/profile/password"),
    E("profile.notifications", "put", "/api/profile/notifications"),
    E("org.read", "get", "/api/org"),
    E("org.update", "patch", "/api/org"),
    E("org.switch", "post", "/api/org/switch"),
    E("members.list", "get", "/api/members"),
    E("members.update", "patch", "/api/members/{member}"),
    E("invites.manage", "get", "/api/invites"),
    E("invites.manage", "post", "/api/invites"),
    E("invites.manage", "delete", "/api/invites/{invite}"),
    E("audit.list", "get", "/api/audit"),
    E("outbox.list", "get", "/api/outbox"),
    E("outbox.retry", "post", "/api/outbox/{email}/retry"),
    E("notifications.list", "get", "/api/notifications"),
    E("notifications.list", "post", "/api/notifications/release"),
    E("notifications.read", "post", "/api/notifications/read-all"),
    E("notifications.read", "post", "/api/notifications/00000000-0000-4000-8000-000000000000/read"),
    E("notifications.test", "post", "/api/notifications/test"),
    E("realtime.ticket", "post", "/api/realtime/ticket"),
    E("files.upload", "post", "/api/files"),
    E("files.read", "get", "/api/files/{file}"),
    E("files.delete", "delete", "/api/files/{file}"),
    E("dashboard.read", "get", "/api/dashboard"),
    E("contact.send", "post", "/api/contact"),
    E("ai.status", "get", "/api/ai/status"),
    E("ai.chat", "post", "/api/ai/chat"),
    E("ai.consent", "get", "/api/ai/consent"),
    E("ai.consent", "post", "/api/ai/consent"),
    E("ai.consent", "delete", "/api/ai/consent"),
    E("ai.memory", "delete", "/api/ai/memory"),
    E("ai.proposals", "get", "/api/ai/proposals"),
    E("ai.proposals", "post", "/api/ai/proposals/{proposal}/confirm"),
    E("ai.proposals", "post", "/api/ai/proposals/{proposal}/cancel"),
    E("ai.settings", "get", "/api/ai/settings"),
    E("ai.settings", "put", "/api/ai/settings"),
    E("ai.usage", "get", "/api/ai/usage"),
    # Business modules: list yours here.
    E("desk.home", "get", "/api/desk/home"),
    E("desk.availability_read", "get", "/api/desk/availability"),
    E("desk.availability_update", "put", "/api/desk/availability"),
    E("desk.settings_read", "get", "/api/desk/settings"),
    E("desk.settings_update", "put", "/api/desk/settings"),
    E("teams.read", "get", "/api/teams"),
    E("teams.manage", "post", "/api/teams"),
    E("teams.manage", "patch", "/api/teams/{team}"),
    E("contacts.read", "get", "/api/contacts"),
    E("contacts.create", "post", "/api/contacts"),
    E("contacts.read", "get", "/api/contacts/duplicates"),
    E("contacts.read", "get", "/api/contacts/{contact}"),
    E("contacts.update", "patch", "/api/contacts/{contact}"),
    E("contacts.note", "post", "/api/contacts/{contact}/notes"),
    E("contacts.merge", "post", "/api/contacts/{contact}/merge"),
    E("contacts.read", "get", "/api/companies"),
    E("companies.create", "post", "/api/companies"),
    E("companies.update", "patch", "/api/companies/{company}"),
    E("inbox.read", "get", "/api/inbox"),
    E("inbox.receive_email", "post", "/api/inbox/receive-email"),
    E("inbox.read", "get", "/api/inbox/{conversation}"),
    E("inbox.update", "patch", "/api/inbox/{conversation}"),
    E("inbox.reply", "post", "/api/inbox/{conversation}/reply"),
    E("inbox.note", "post", "/api/inbox/{conversation}/notes"),
    E("calls.log", "post", "/api/calls"),
    E("canned.read", "get", "/api/canned"),
    E("canned.manage", "post", "/api/canned"),
    E("canned.read", "get", "/api/canned/{canned}?conversation={conversation}"),
    E("canned.manage", "patch", "/api/canned/{canned}"),
    E("canned.manage", "delete", "/api/canned/{canned}"),
    E("tickets.read", "get", "/api/tickets"),
    E("tickets.create", "post", "/api/tickets"),
    E("tickets.read", "get", "/api/tickets/{ticket}"),
    E("tickets.update", "patch", "/api/tickets/{ticket}"),
    E("tickets.reply", "post", "/api/tickets/{ticket}/reply"),
    E("tickets.note", "post", "/api/tickets/{ticket}/notes"),
    E("tickets.merge", "post", "/api/tickets/{ticket}/merge"),
    E("public.desk", "get", "/api/public/desk"),
    E("public.contact", "post", "/api/public/contact"),
    E("public.chat", "get", "/api/public/chat"),
    E("public.chat", "post", "/api/public/chat"),
    E("public.chat", "post", "/api/public/chat/socket"),
    E("public.survey", "get", "/api/public/survey"),
    E("public.survey", "post", "/api/public/survey"),
    E("notes.read", "get", "/api/notes"),
    E("notes.create", "post", "/api/notes"),
    E("notes.read", "get", "/api/notes/{note}"),
    E("notes.update", "patch", "/api/notes/{note}"),
    E("notes.delete", "delete", "/api/notes/{note}"),
    E("notes.read", "get", "/api/notes/{note}/attachment"),
]
DESK_PATHS = tuple(
    f"/api/{p}" for p in ("desk", "teams", "contacts", "companies", "inbox", "calls", "canned", "tickets")
)
ABOUT_ONE_RECORD = [e for e in ENDPOINTS if "{" in e.path]


@pytest.fixture
def world(users, org):
    """One record of everything, in the first organisation."""
    top = users[ROLES[0]]

    ticket = ticket_from_form(
        org, name="Mina Das", email="mina@mailbox.in", subject="Help", message="It broke today."
    )
    note = Note.objects.for_org(org).create(title="A note", author=top)
    stored = save_upload(top, SimpleUploadedFile("a.txt", b"hello"))
    return {
        "ticket": ticket.pk,
        "conversation": ticket.conversation_id,
        "contact": ticket.contact_id,
        "team": ticket.team_id,
        "company": Company.objects.for_org(org).create(name="Das Traders").pk,
        "canned": CannedResponse.objects.for_org(org).create(title="Hi", body="Hello").pk,
        "note": note.pk,
        "file": stored.pk,
        "member": Membership.objects.get(org=org, user=users[ROLES[-1]]).pk,
        "invite": invite(fake_request(top), "new.person@test.example", ROLES[-1]).pk,
        "email": EmailOutbox.objects.filter(org=org).first().pk,
        "proposal": create_proposal(top, "add_note", {"title": "x"}, "Add x?").pk,
    }


@pytest.mark.parametrize("principal", PRINCIPALS)
@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=lambda e: f"{e.method.upper()} {e.path}")
def test_policy_matrix(endpoint, principal, users, world):
    check(endpoint, principal, users, world)


@pytest.mark.parametrize("endpoint", ABOUT_ONE_RECORD, ids=lambda e: f"{e.method.upper()} {e.path}")
def test_another_organisations_record_does_not_exist(endpoint, stranger, world):
    check_isolation(endpoint, stranger, world)


def test_every_route_goes_through_the_policy():
    known = set(load_policy()["actions"])
    routed = set()
    for pattern, view, method, action in routed_actions():
        assert view is not None and issubclass(view, PolicyAPIView), f"{pattern} bypasses the policy"
        assert action in known, f"{method} {pattern} maps to unknown action {action!r}"
        routed.add(action)
    assert routed == known, f"policy actions without a route: {known - routed}"


def test_matrix_covers_every_action():
    assert {e.action for e in ENDPOINTS} == set(load_policy()["actions"])


def test_unknown_actions_are_denied():
    assert allowed_principals("does.not.exist") == allowed_principals(None) == frozenset()


@pytest.mark.parametrize(
    "action,expected",
    [
        ("members.update", {"admin"}),
        ("invites.manage", {"admin"}),
        ("org.update", {"admin"}),
        ("audit.list", {"admin"}),
        ("outbox.list", {"admin"}),
        ("ai.settings", {"admin"}),
        ("ai.usage", {"admin"}),
        ("teams.manage", {"admin"}),
        ("canned.manage", {"admin"}),
        ("desk.settings_update", {"admin"}),
        ("contacts.merge", {"admin", "supervisor"}),
        ("platform.demo_reset", {"platform"}),
        ("system.tick", {"internal"}),
        ("system.nightly", {"internal"}),
        ("auth.register", {"anonymous"}),
    ],
)
def test_sensitive_actions_stay_narrow(action, expected):
    """Guards against someone loosening policy.json by accident."""
    assert allowed_principals(action) == frozenset(expected)


def test_a_viewer_may_change_nothing_of_the_desk():
    writes = [e for e in ENDPOINTS if e.method != "get" and e.path.startswith(DESK_PATHS)]
    assert len(writes) > 20
    for endpoint in writes:
        assert "viewer" not in allowed_principals(endpoint.action), endpoint


def test_scopes_say_who_sees_every_team(users):
    seen = {role for role, user in users.items() if policy.in_scope(user, "desk.all_teams")}
    assert seen == {"admin", "supervisor", "viewer"}
    assert not policy.in_scope(users["admin"], "no.such_scope")


def test_the_product_ships_without_the_example_module():
    shipped = json.loads(settings.PRODUCT_PATH.read_text(encoding="utf-8"))
    assert shipped["features"]["notes"] is False
    assert "/notes" not in {item["to"] for item in shipped["nav"]}


def test_platform_actions_need_the_operator_not_a_role(users):
    owner = users[ROLES[0]]
    assert client_as(owner).get("/api/platform/demo-data").status_code == 403
    owner.is_platform_admin = True
    owner.save()
    assert client_as(owner).get("/api/platform/demo-data").status_code == 200
    # No API can set the flag.
    client_as(users[ROLES[1]]).patch("/api/profile", {"full_name": "Me", "is_platform_admin": True})
    users[ROLES[1]].refresh_from_db()
    assert users[ROLES[1]].is_platform_admin is False


def test_a_feature_that_is_off_is_denied_to_everyone(users, monkeypatch):
    config = copy.deepcopy(product.get_product())
    config["features"]["notes"] = False
    monkeypatch.setattr(product, "get_product", lambda: config)
    for user in users.values():
        assert client_as(user).get("/api/notes").status_code == 403


def test_a_broken_policy_file_is_refused():
    raw = json.loads(settings.POLICY_PATH.read_text(encoding="utf-8"))
    features = set(product.get_product()["features"])
    policy.validate(raw, ROLES, features)
    for change in (
        {"default": "allow"},
        {"actions": {"x": {"roles": []}}},
        {"actions": {"x": {"roles": ["superuser"]}}},
        {"actions": {"x": {"roles": ["internal", "admin"]}}},
        {"actions": {"x": {"roles": ["admin"], "feature": "nope"}}},
    ):
        with pytest.raises(ImproperlyConfigured):
            policy.validate({**raw, **change}, ROLES, features)


def test_every_menu_item_is_a_page_with_a_rule():
    routes = load_policy()["routes"]
    config = product.get_product()
    assert config["home"] in routes
    for item in config["nav"]:
        assert item["to"] in routes, f"{item['label']} has no entry under routes in policy.json"
