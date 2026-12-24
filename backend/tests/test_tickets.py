"""Tickets: numbers, assignment in turn, changes, merging and the satisfaction survey."""

import re
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from contacts.services import create_contact
from core.models import AuditLog
from inbox import services as inbox
from notifications.models import EmailOutbox, Notification
from teams import services as teams
from tickets import services
from tickets.models import Survey, Ticket

from .conftest import client_as
from .desk import email_from, put_in, team, ticket_for


@pytest.fixture
def desk(users, org):
    put_in(team(org), users["agent"])
    put_in(team(org, "Sales"), users["sales_rep"])
    return org


def patch(user, ticket, **data):
    return client_as(user).patch(f"/api/tickets/{ticket.pk}", data, format="json")


# ---------------------------------------------------------------- opening
def test_numbers_count_up_in_each_organisation(users, stranger, desk):
    assert [ticket_for(desk, f"c{i}@mailbox.in").code for i in range(2)] == ["CD-000001", "CD-000002"]
    assert ticket_for(stranger.org).code == "CD-000001"


def test_a_ticket_from_a_conversation_and_one_by_hand(users, desk):
    client = client_as(users["agent"])
    conversation = email_from(desk)
    made = client.post(
        "/api/tickets", {"conversation": str(conversation.pk), "priority": "high"}, format="json"
    )
    assert made.status_code == 201 and made.data["subject"] == "Broken lamp"
    assert made.data["conversation"]["messages"][0]["body"] == "It broke."
    again = client.post("/api/tickets", {"conversation": str(conversation.pk)}, format="json")
    assert again.status_code == 400
    body = {"contact": str(conversation.contact_id), "subject": "Call back", "message": "Asked twice"}
    by_hand = client.post("/api/tickets", body, format="json")
    assert by_hand.status_code == 201
    assert by_hand.data["conversation"]["messages"][0]["kind"] == "note"  # nothing was sent to the customer
    assert not EmailOutbox.objects.filter(to_email="mina@mailbox.in").exists()
    assert {t["number"] for t in by_hand.data["other_tickets"]} == {made.data["number"]}
    assert client.post("/api/tickets", {"subject": "Whose?"}, format="json").status_code == 400


# ---------------------------------------------------------------- round robin
@pytest.fixture
def in_turn(users, org, make_user):
    """A Support team of three that assigns by itself."""
    people = [make_user(org, "agent", name=name) for name in ("Anu", "Bala", "Chitra")]
    support = team(org)
    put_in(support, *people)
    support.auto_assign = True
    support.save()
    return people


def names(org, count):
    return [ticket_for(org, f"c{i}@mailbox.in").assignee for i in range(count)]


def test_tickets_go_round(in_turn, org):
    anu, bala, chitra = in_turn
    assert names(org, 5) == [anu, bala, chitra, anu, bala]
    assert Notification.objects.filter(kind="ticket_assigned", user=anu).count() == 2


def test_away_people_are_skipped_and_come_back(in_turn, org):
    anu, bala, chitra = in_turn
    assert client_as(bala).put("/api/desk/availability", {"away": True}, format="json").data == {"away": True}
    assert names(org, 3) == [anu, chitra, anu]
    teams.set_away(bala, False)
    assert names(org, 1) == [bala]  # who waited longest


def test_nobody_available_leaves_the_ticket_unassigned(in_turn, org):
    for person in in_turn:
        teams.set_away(person, True)
    assert names(org, 1) == [None]


def test_people_who_left_or_only_read_are_skipped(in_turn, org):
    from orgs.models import Membership

    anu, bala, chitra = in_turn
    Membership.objects.filter(user=anu).update(is_active=False)
    Membership.objects.filter(user=bala).update(role="viewer")
    assert names(org, 2) == [chitra, chitra]


def test_a_manual_team_assigns_nobody(users, desk):
    assert ticket_for(desk).assignee is None


def test_moving_to_a_team_that_assigns_in_turn(users, in_turn, org):
    ticket = ticket_for(org, team_name="Billing")
    moved = patch(users["supervisor"], ticket, team=str(team(org).pk))
    assert moved.data["assignee"]["name"] == "Anu"


# ---------------------------------------------------------------- changing
def test_agents_reach_only_their_teams_tickets(users, desk):
    mine, theirs = ticket_for(desk), ticket_for(desk, "b@mailbox.in", team_name="Sales")
    agent = client_as(users["agent"])
    assert [t["id"] for t in agent.get("/api/tickets").data["results"]] == [str(mine.pk)]
    for path, body in (("", None), ("/reply", {"body": "x"}), ("/notes", {"body": "x"})):
        url = f"/api/tickets/{theirs.pk}{path}"
        assert (agent.post(url, body) if body else agent.get(url)).status_code == 404
    assert patch(users["agent"], theirs, status="closed").status_code == 404
    # Assigned by a supervisor: now they may.
    services.update_ticket(
        users["supervisor"], theirs, {"team": team(desk).pk, "assignee": users["agent"].pk}
    )
    assert agent.get(f"/api/tickets/{theirs.pk}").status_code == 200


def test_changes_are_audited_and_the_new_assignee_hears(users, desk):
    ticket = ticket_for(desk)
    changed = patch(
        users["supervisor"], ticket, assignee=str(users["agent"].pk), status="open", type="problem"
    )
    assert changed.status_code == 200 and changed.data["type"] == "problem"
    entry = AuditLog.objects.get(action="tickets.updated")
    assert entry.actor == users["supervisor"] and entry.meta["status"] == ["new", "open"]
    assert Notification.objects.get(kind="ticket_assigned").user == users["agent"]
    patch(users["agent"], ticket, assignee=str(users["agent"].pk))  # no change, no second message
    assert Notification.objects.filter(kind="ticket_assigned").count() == 1


def test_someone_outside_the_team_cannot_be_assigned(users, desk):
    ticket = ticket_for(desk)
    assert patch(users["agent"], ticket, assignee=str(users["sales_rep"].pk)).status_code == 400
    services.update_ticket(users["agent"], ticket, {"assignee": users["agent"].pk})
    moved = patch(users["agent"], ticket, team=str(team(desk, "Sales").pk))
    assert moved.status_code == 200 and moved.data["assignee"] is None  # not in Sales


def test_replying_from_the_ticket(users, desk):
    ticket = ticket_for(desk)
    client = client_as(users["agent"])
    assert client.post(f"/api/tickets/{ticket.pk}/reply", {"body": "Hello"}).status_code == 201
    ticket.refresh_from_db()
    assert ticket.status == "open" and ticket.assignee == users["agent"] and ticket.first_responded_at
    email = EmailOutbox.objects.get(kind="customer_reply")
    assert "CD-000001" in email.subject
    services.update_ticket(users["agent"], ticket, {"status": "closed"})
    refused = client.post(f"/api/tickets/{ticket.pk}/reply", {"body": "One more"})
    assert refused.status_code == 400 and "Reopen it first" in refused.data["detail"]


# ---------------------------------------------------------------- merging
def merge(user, keep, other):
    return client_as(user).post(f"/api/tickets/{keep.pk}/merge", {"other": str(other.pk)}, format="json")


def test_merging_duplicates(users, desk):
    keep, other = ticket_for(desk), ticket_for(desk)
    inbox.receive(keep.conversation, "First message")
    inbox.receive(other.conversation, "Second message")
    assert merge(users["sales_rep"], keep, other).status_code == 403
    merged = merge(users["agent"], keep, other)
    assert merged.status_code == 200, merged.data
    texts = [m["body"] for m in merged.data["conversation"]["messages"]]
    assert texts[:2] == ["First message", "Second message"] and "CD-000002 was merged" in texts[2]
    other.refresh_from_db()
    assert other.status == "closed" and other.merged_into == keep
    # The merged one is finished: it cannot be changed, answered or merged again.
    assert patch(users["agent"], other, status="open").status_code == 400
    assert client_as(users["agent"]).post(f"/api/tickets/{other.pk}/reply", {"body": "x"}).status_code == 400
    assert merge(users["agent"], keep, other).status_code == 400
    # An answer to the old email lands in the ticket that stayed.
    token = other.conversation.thread_token
    found, created = inbox.receive_email(
        desk, from_email="mina@mailbox.in", subject=f"Re: [ref:{token}]", body="Third"
    )
    assert found == keep.conversation and created is False


def test_what_cannot_be_merged(users, desk):
    keep = ticket_for(desk)
    assert merge(users["agent"], keep, keep).status_code == 400
    someone_else = ticket_for(desk, "other@mailbox.in")
    refused = merge(users["agent"], keep, someone_else)
    assert refused.status_code == 400 and "two different contacts" in refused.data["other"]
    services.update_ticket(users["agent"], keep, {"status": "resolved"})
    assert merge(users["agent"], keep, ticket_for(desk)).status_code == 400
    hidden = ticket_for(desk, team_name="Sales")
    assert merge(users["agent"], ticket_for(desk), hidden).status_code == 404


# ---------------------------------------------------------------- survey
def solve(user, ticket) -> str:
    services.update_ticket(user, ticket, {"status": "resolved"})
    email = EmailOutbox.objects.filter(kind="csat_survey").first()
    return re.search(r"survey\?token=(\S+)", email.body).group(1)


def answer(token, **body):
    return APIClient().post("/api/public/survey", {"token": token, "rating": 5, **body}, format="json")


def test_a_survey_link_works_once(users, desk):
    ticket = ticket_for(desk, assignee=users["agent"].pk)
    token = solve(users["agent"], ticket)
    assert Survey.objects.for_org(desk).get().token_hash != token
    page = APIClient().get(f"/api/public/survey?token={token}").data
    assert page == {"status": "ok", "business": "First Org", "ticket": "CD-000001"}
    for bad in (0, 6, "x"):
        assert answer(token, rating=bad).status_code == 400
    assert answer(token, rating=4, comment="Good").status_code == 200
    second = answer(token, rating=1)
    assert second.status_code == 410 and second.data["status"] == "used"
    survey = Survey.objects.for_org(desk).get()
    assert (survey.rating, survey.comment, survey.agent) == (4, "Good", users["agent"])
    shown = client_as(users["agent"]).get(f"/api/tickets/{ticket.pk}").data["survey"]
    assert shown == {"rating": 4, "comment": "Good"}


def test_a_survey_link_expires_after_seven_days(users, desk, monkeypatch):
    token = solve(users["agent"], ticket_for(desk))
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now + timedelta(days=6, hours=23))
    assert APIClient().get(f"/api/public/survey?token={token}").data["status"] == "ok"
    monkeypatch.setattr(timezone, "now", lambda: now + timedelta(days=7, seconds=5))
    assert APIClient().get(f"/api/public/survey?token={token}").data["status"] == "expired"
    assert answer(token).status_code == 410
    assert Survey.objects.for_org(desk).get().rating is None
    assert APIClient().get("/api/public/survey?token=made-up").data == {"status": "invalid"}


def test_solving_again_replaces_an_unused_link_and_asks_nobody_twice(users, desk):
    ticket = ticket_for(desk)
    first = solve(users["agent"], ticket)
    services.update_ticket(users["agent"], ticket, {"status": "open"})
    second = solve(users["agent"], ticket)
    assert answer(first).status_code == 410 and answer(second).status_code == 200
    services.update_ticket(users["agent"], ticket, {"status": "open"})
    services.update_ticket(users["agent"], ticket, {"status": "resolved"})
    assert EmailOutbox.objects.filter(kind="csat_survey").count() == 2


def test_no_survey_without_an_address_or_for_a_merged_ticket(users, desk):
    contact = create_contact(users["agent"], {"name": "Ravi", "phone": "9876543210"})
    ticket = services.create_ticket(users["agent"], contact, {"subject": "Called"})
    services.update_ticket(users["agent"], ticket, {"status": "resolved"})
    services.merge_tickets(users["agent"], ticket_for(desk), ticket_for(desk))
    assert not EmailOutbox.objects.filter(kind="csat_survey").exists()


def test_nobody_reads_the_link_in_the_email_log(users, desk):
    token = solve(users["agent"], ticket_for(desk))
    log = client_as(users["admin"]).get("/api/outbox").content.decode()
    assert "How did First Org do?" in log and token not in log


# ---------------------------------------------------------------- teams and homes
def test_admins_manage_teams(users, stranger, desk):
    admin = client_as(users["admin"])
    body = {"name": "Night shift", "auto_assign": True, "members": [str(users["agent"].pk)]}
    made = admin.post("/api/teams", body, format="json")
    row = next(t for t in made.data["results"] if t["name"] == "Night shift")
    assert row["auto_assign"] and [m["id"] for m in row["members"]] == [str(users["agent"].pk)]
    url = f"/api/teams/{row['id']}"
    assert admin.patch(url, {"members": []}, format="json").status_code == 200
    assert admin.patch(url, {"name": "support"}, format="json").status_code == 400  # taken
    for outsider in (users["viewer"], stranger):
        assert admin.patch(url, {"members": [str(outsider.pk)]}, format="json").status_code == 400


def test_the_agents_home(users, desk):
    ticket_for(desk, assignee=users["agent"].pk)
    ticket_for(desk, "b@mailbox.in", team_name="Sales")
    inbox.start_chat(desk, name="Ravi", email="ravi@mailbox.in", message="Hello there")
    data = client_as(users["agent"]).get("/api/desk/home").data
    assert {t["key"]: t["value"] for t in data["tiles"]} == {"mine": 1, "breaching": 0, "chats": 1}
    lists = {row["key"]: [i["title"] for i in row["items"]] for row in data["lists"]}
    assert lists == {"mine": ["CD-000001 Broken lamp"], "breaching": [], "chats": ["Ravi"]}


def test_the_supervisors_home(users, desk):
    ticket_for(desk)
    ticket_for(desk, "b@mailbox.in", team_name="Sales")
    client_as(users["agent"]).get("/api/desk/availability")  # their page is open
    teams.seen(users["sales_rep"])
    teams.set_away(users["sales_rep"], True)
    data = client_as(users["supervisor"]).get("/api/desk/home").data
    tiles = {t["key"]: t["value"] for t in data["tiles"]}
    assert tiles["open"] == 2 and tiles["unassigned"] == 2
    assert tiles["online"] == 2  # the agent and the supervisor; the sales rep is away
    points = {p["x"]: p["y"] for p in data["charts"][0]["points"]}
    assert points == {"Support": 1, "Billing": 0, "Sales": 1}
    viewer = client_as(users["viewer"]).get("/api/desk/home").data
    assert "mine" not in {t["key"] for t in viewer["tiles"]} and "open" in {t["key"] for t in viewer["tiles"]}


def test_ticket_views(users, desk):
    ticket_for(desk, assignee=users["agent"].pk)
    done = ticket_for(desk, "b@mailbox.in")
    services.update_ticket(users["agent"], done, {"status": "closed"})
    client = client_as(users["agent"])
    counts = {
        view: client.get(f"/api/tickets?view={view}").data["count"]
        for view in ("", "open", "mine", "unassigned", "breaching", "breached")
    }
    assert counts == {"": 2, "open": 1, "mine": 1, "unassigned": 0, "breaching": 0, "breached": 0}
    assert client.get("/api/tickets?status=closed").data["results"][0]["number"] == "CD-000002"
    assert Ticket.objects.for_org(desk).count() == 2
