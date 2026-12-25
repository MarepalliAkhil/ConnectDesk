"""Demo data: idempotent, reset touches demo rows only, and the shared accounts cannot spoil it."""

import threading

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from ai.evals import runner
from calls import engine, ivr
from calls.models import AgentState, Call, Callback, DoNotCall
from contacts.services import duplicate_groups
from core.models import AuditLog
from demo import reset, safety, seed
from demo.access import BUSINESSES, demo_account_for, demo_email
from demo.safety import DemoResetRefused, delete_demo_data
from deskai import demo_seed as desk_demo
from deskai import insights
from deskai.models import CallCoaching, Objection, QAReview, Triage
from inbox.models import CannedResponse, Channel, Conversation
from kb.models import Article
from kb.services import public_articles
from notes.models import Note
from orgs.models import Membership, Organisation
from orgs.services import create_organisation, join
from sales.models import Campaign, FollowUp, Lead
from sales.performance import performance
from sales.views import end_of_today
from teams.services import teams
from tickets import sla
from tickets.models import Status, Survey, Ticket
from tickets.services import ticket_from_form

from .conftest import PASSWORD, ROLES, client_as, sign_in


def snapshot() -> dict:
    """Every row of every model, by primary key."""
    from django.apps import apps

    return {m._meta.label: list(m._base_manager.order_by("pk").values()) for m in apps.get_models()}


@pytest.fixture
def demo_on(settings, db):
    settings.DEMO_MODE = settings.DEMO_LOGIN_ENABLED = True
    seed.seed_demo()
    return settings


def test_seeding_twice_changes_nothing(db):
    call_command("seed_demo", verbosity=0)
    first = snapshot()
    call_command("seed_demo", verbosity=0)
    assert snapshot() == first
    assert User.objects.count() == len(BUSINESSES) * len(ROLES)
    assert set(Organisation.objects.filter(is_demo=True).values_list("name", flat=True)) == set(
        BUSINESSES.values()
    )
    assert seed.demo_status()["missing_roles"] == []


def test_seeding_fills_in_only_what_is_missing(db):
    seed.seed_demo()
    Note.everything.filter(title="Pricing ideas").delete()
    User.objects.get(email=demo_email("viewer")).delete()
    seed.seed_demo()
    assert Note.everything.filter(title="Pricing ideas").count() == 1
    assert demo_account_for("viewer") is not None


def test_a_reset_rebuilds_the_demo_and_leaves_every_real_row_alone(users, demo_on):
    owner = users["admin"]
    client_as(owner).post("/api/notes", {"title": "Real note"}, format="json")
    sign_in(owner)
    demo = demo_account_for("agent")
    client_as(demo).post("/api/notes", {"title": "Scribble"}, format="json")
    orgs, people = [owner.org.pk], [u.pk for u in users.values()]

    def real_rows():
        return [
            list(User.objects.filter(pk__in=people).order_by("pk").values()),
            list(Membership.objects.filter(org__in=orgs).order_by("pk").values()),
            list(Note.everything.filter(org__in=orgs).values()),
            list(AuditLog.objects.filter(org__in=orgs).order_by("pk").values()),
        ]

    before = real_rows()
    assert reset.reset_demo_data()["skipped"] is False
    assert real_rows() == before
    assert not Note.everything.filter(title="Scribble").exists()
    assert demo_account_for("agent").pk != demo.pk


def test_a_reset_that_would_touch_a_real_row_changes_nothing(users, demo_on):
    # A real person was put in the demo organisation by hand.
    join(demo_account_for("admin").org, users["agent"], "viewer")
    before = snapshot()
    with pytest.raises(DemoResetRefused, match="nothing was changed"):
        delete_demo_data()
    with pytest.raises(CommandError):
        call_command("seed_demo", reset=True)
    assert snapshot() == before


def test_a_demo_person_in_a_real_organisation_blocks_the_reset_too(users, demo_on):
    join(users["admin"].org, demo_account_for("agent"), "viewer")
    with pytest.raises(DemoResetRefused):
        delete_demo_data()


def test_nothing_is_reset_outside_demo_mode(settings, db):
    seed.seed_demo()
    settings.DEMO_MODE = False
    before = snapshot()
    assert reset.reset_demo_data() == {"skipped": True} and reset.start_reset_in_background() == "skipped"
    assert snapshot() == before


# ---------------------------------------------------------------- one-click sign-in
def demo_login(role, client=None, **extra):
    return (client or APIClient()).post("/api/auth/demo-login", {"role": role, **extra}, format="json")


@pytest.mark.parametrize("role", ROLES)
def test_one_click_sign_in(demo_on, role):
    client = APIClient()
    assert demo_login(role, client).data["user"]["email"] == demo_email(role)
    assert client.get("/api/auth/me").data["user"]["role"] == role
    accounts = client.get("/api/demo/config").data["accounts"]
    assert [a["role"] for a in accounts] == list(ROLES) and all(a["ready"] for a in accounts)


def test_each_business_has_its_own_accounts(demo_on):
    response = demo_login("agent", business="marigold")
    assert response.data["user"]["org"]["name"] == BUSINESSES["marigold"]
    assert response.data["user"]["email"] == "agent.marigold@demo.example"
    assert demo_login("agent", business="nowhere").status_code == 400


def test_a_demo_from_an_earlier_version_is_taken_over(db):
    Organisation.objects.create(name="Northwind Demo", is_demo=True)
    seed.seed_demo()
    assert safety.demo_orgs().count() == len(BUSINESSES)


def test_the_demo_has_what_the_tour_needs(db):
    counts = seed.seed_demo()
    assert (counts["people"], counts["contacts"], counts["tickets"]) == (10, 40, 45)
    # Day 2's 60, and Day 4's spike of one problem this morning (deskai/demo_seed.py).
    assert Conversation.everything.count() == 60 + desk_demo.EXTRA
    assert Article.everything.count() == counts["kb"] == 50
    assert Call.everything.count() == 200 and Lead.everything.count() == counts["sales"] == 120
    assert Campaign.everything.count() == 2
    assert set(Conversation.everything.values_list("channel", flat=True)) == set(Channel.values)
    assert set(Ticket.everything.values_list("status", flat=True)) == set(Status.values)
    assert Survey.everything.exclude(rating=None).count() >= 8
    for org in safety.demo_orgs():
        tickets = Ticket.objects.for_org(org)
        assert tickets.filter(sla.breaching_soon()).exists() and tickets.filter(sla.breached()).exists()
        assert CannedResponse.objects.for_org(org).count() == 5
        assert duplicate_groups(org)
        assert ivr.check(engine.call_settings(org).ivr, {str(t.pk) for t in teams(org)})[1] == []
        assert DoNotCall.objects.for_org(org).count() == 3 and Callback.objects.for_org(org).count() == 5
        # Nobody is shown as available: a simulated call would ring at an empty chair.
        assert not AgentState.objects.for_org(org).filter(state="available").exists()
        rep = User.objects.get(memberships__org=org, memberships__role="sales_rep")
        planned = FollowUp.objects.for_org(org).filter(rep=rep, status="open")
        now = timezone.now()
        assert planned.filter(due_at__lt=now).count() == 3
        assert planned.filter(due_at__gte=now, due_at__lt=end_of_today(org, now)).count() == 3
        assert {r["name"] for r in performance(rep, now, "week")["reps"]} == {rep.full_name}
        # Desk AI: help articles, triage history and a queue, QA, coaching, insights.
        assert (
            public_articles(org).count() >= 20
            and Article.objects.for_org(org).filter(status="draft").exists()
        )
        rows = Triage.objects.for_org(org)
        assert rows.count() == Conversation.objects.for_org(org).count()
        assert (
            rows.filter(status="confirmed").exists()
            and rows.filter(status="pending", overall__lt=50).exists()
        )
        reviews = QAReview.objects.for_org(org)
        assert reviews.filter(status="final").count() >= 8 and reviews.filter(status="draft").exists()
        assert (
            Lead.objects.for_org(org).filter(score__gt=50).exists()
            and CallCoaching.objects.for_org(org).exists()
        )
        assert Objection.objects.for_org(org).count() == 4
        overview = insights.overview(org)
        assert overview["emerging"] and overview["deflection"] and overview["acceptance"]
        assert sum(float(d["cost"]) for d in overview["cost"]) > 0
        # The next ticket carries on after the seeded numbers.
        contact = tickets.first().contact
        made = ticket_from_form(org, name="A B", email=contact.email, subject="Hi there", message="Hello")
        assert made.number == tickets.count()


def test_switching_signs_the_previous_person_out(demo_on, users):
    client = sign_in(users["admin"])
    old = client.cookies[demo_on.REFRESH_COOKIE].value
    assert demo_login("viewer", client).status_code == 200
    client.cookies[demo_on.REFRESH_COOKIE] = old
    assert client.post("/api/auth/refresh").status_code == 401


def test_a_real_account_can_never_be_reached(demo_on, users):
    response = demo_login("admin", email=users["admin"].email, user_id=str(users["admin"].pk))
    assert response.data["user"]["email"] == demo_email("admin")
    assert demo_login("superuser").status_code == 400
    User.objects.filter(email=demo_email("admin")).delete()
    assert demo_login("admin").status_code == 409  # not replaced by a real admin


@pytest.mark.parametrize("mode,login", [(True, False), (False, True), (False, False)])
def test_buttons_need_both_settings(demo_on, mode, login):
    demo_on.DEMO_MODE, demo_on.DEMO_LOGIN_ENABLED = mode, login
    assert demo_login("admin").status_code == 404
    assert APIClient().get("/api/demo/config").data == {"demo_login": False, "accounts": []}


def test_demo_sign_in_is_rate_limited(demo_on):
    client = APIClient()
    codes = [demo_login("viewer", client).status_code for _ in range(31)]
    assert codes == [200] * 30 + [429]


def test_demo_accounts_have_no_password_unless_you_set_one(db, monkeypatch):
    seed.seed_demo()
    assert not demo_account_for("admin").has_usable_password()
    delete_demo_data()
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    seed.seed_demo()
    assert demo_account_for("admin").check_password(PASSWORD)


def test_shared_accounts_cannot_change_what_others_rely_on(demo_on):
    owner = demo_account_for("admin")
    client = client_as(owner)
    someone = Membership.objects.exclude(user=owner).first().pk
    attempts = [
        client.post("/api/profile/password", {"current_password": "x", "new_password": PASSWORD}),
        client.patch("/api/profile", {"full_name": "Rude Name"}),
        client.patch("/api/org", {"name": "Rude Name"}),
        client.post("/api/invites", {"email": "friend@mailbox.in"}),
        client.patch(f"/api/members/{someone}", {"role": "viewer"}),
        client.put("/api/ai/settings", {"enabled": True}, format="json"),
    ]
    assert [a.status_code for a in attempts] == [403] * len(attempts)
    assert client.post("/api/notes", {"title": "Notes are fine"}).status_code == 201


def test_a_demo_admin_can_set_up_the_desk_and_a_supervisor_only_looks(demo_on):
    admin, supervisor = (client_as(demo_account_for(role)) for role in ("admin", "supervisor"))
    hours = {"hours": {"0": ["08:00", "20:00"]}, "holidays": [{"date": "2027-05-01", "name": "May Day"}]}
    target = {"normal": {"first_response_minutes": 60, "resolution_minutes": 600}}
    assert admin.put("/api/desk/settings", {**hours, "targets": target}, format="json").status_code == 200
    made = admin.post("/api/teams", {"name": "Night shift", "auto_assign": True}, format="json")
    assert made.status_code == 201
    team = next(t for t in made.data["results"] if t["name"] == "Night shift")
    changed = admin.patch(f"/api/teams/{team['id']}", {"auto_assign": False}, format="json")
    assert changed.status_code == 200
    assert supervisor.get("/api/desk/settings").data["hours"] == {"0": ["08:00", "20:00"]}
    assert supervisor.get("/api/teams").status_code == 200
    assert supervisor.put("/api/desk/settings", hours, format="json").status_code == 403
    assert supervisor.post("/api/teams", {"name": "Mine"}, format="json").status_code == 403
    assert supervisor.patch(f"/api/teams/{team['id']}", {}, format="json").status_code == 403


def test_no_password_link_for_demo_accounts(demo_on):
    from notifications.models import EmailOutbox

    APIClient().post("/api/auth/password-reset", {"email": demo_email("admin")})
    assert not EmailOutbox.objects.filter(kind="password_reset").exists()


# ---------------------------------------------------------------- the operator's box and the nightly job
@pytest.fixture
def operator(make_user):
    user = make_user(name="The Operator")
    create_organisation("Operator Ltd", user)
    user.is_platform_admin = True
    user.save()
    return user


def test_operator_resets_the_demo_after_typing_reset(demo_on, operator, monkeypatch):
    started = []
    monkeypatch.setattr(reset, "start_reset_in_background", lambda: started.append(1) or "started")
    client = client_as(operator)
    assert client.get("/api/platform/demo-data").data["demo_mode"] is True
    assert client.post("/api/platform/demo-data", {"confirm": "yes"}).status_code == 400 and not started
    assert client.post("/api/platform/demo-data", {"confirm": "RESET"}).status_code == 202 and started
    demo_on.DEMO_MODE = False
    assert client.post("/api/platform/demo-data", {"confirm": "RESET"}).status_code == 409


@pytest.mark.django_db(transaction=True)
def test_background_reset_runs_once_and_reports(settings):
    settings.DEMO_MODE = True
    seed.seed_demo()
    assert reset.start_reset_in_background() == "started"
    next(t for t in threading.enumerate() if t.name == "demo-reset").join(30)
    assert reset.last_reset()["state"] == "done", reset.last_reset()
    assert demo_account_for("admin") is not None
    with reset._lock:
        assert reset.start_reset_in_background() == "running"


def test_first_run_free(db, settings, monkeypatch, capsys):
    monkeypatch.setenv("DJANGO_LOAD_DOTENV", "0")
    settings.DEMO_MODE = False
    call_command("first_run_free")
    assert not User.objects.exists() and "DEMO_MODE is not on" in capsys.readouterr().out
    settings.DEMO_MODE = True
    call_command("first_run_free")
    assert User.objects.count() == len(BUSINESSES) * len(ROLES)
    before = snapshot()
    call_command("first_run_free")
    assert "nothing was seeded or reset" in capsys.readouterr().out and snapshot() == before


def test_first_run_refuses_neons_pooled_address(db, monkeypatch):
    from django.db import connection

    monkeypatch.setitem(connection.settings_dict, "HOST", "ep-x-pooler.ap-southeast-1.aws.neon.tech")
    with pytest.raises(CommandError, match="pooler"):
        call_command("first_run_free")


def test_evaluation_cases_match_the_demo_data(db):
    seed.seed_demo()
    report = runner.run_all({r: demo_account_for(r) for r in ROLES})
    failed = [r for results in report["sets"].values() for r in results if not r["passed"]]
    assert not failed and not report["skipped"]
    assert safety.demo_orgs().count() == len(BUSINESSES)


@pytest.mark.django_db
def test_seeding_is_quick_over_a_remote_database(django_assert_max_num_queries):
    """The first deployment seeds Neon from a PC: every query is a round trip, so the count is capped."""
    from io import StringIO

    out = StringIO()
    with django_assert_max_num_queries(3500):
        call_command("seed_demo", stdout=out)
    lines = out.getvalue().splitlines()
    assert any("bluekite" in ln and "deskai" in ln for ln in lines)  # progress for every section
    assert Article.objects.for_org(demo_account_for("agent").org).filter(slug="").count() == 0
    assert public_articles(demo_account_for("agent").org).exists()
    from kb.search import find

    hits = find(demo_account_for("agent").org, "my router light is red", public_only=True)
    assert hits and hits[0].article.title == "Router lights and what they mean"  # bulk index works
