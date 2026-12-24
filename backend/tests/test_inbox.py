"""The inbox: who sees what, filters and views, email threads, replies, notes, calls, canned responses."""

import re

import pytest

from core.models import AuditLog
from inbox import canned, services
from inbox.models import CannedResponse, Conversation
from notifications.models import EmailOutbox
from tickets import services as tickets

from .conftest import client_as
from .desk import email_from, freeze, ist_after, put_in, team, ticket_for


@pytest.fixture
def desk(users, org):
    put_in(team(org), users["agent"])
    put_in(team(org, "Sales"), users["sales_rep"])
    return org


def listed(user, **params):
    response = client_as(user).get("/api/inbox", params)
    assert response.status_code == 200, response.data
    return [c["subject"] for c in response.data["results"]]


def test_people_see_their_own_teams_and_what_is_assigned_to_them(users, desk):
    support = email_from(desk, subject="Support question")
    sales = email_from(desk, "b@mailbox.in", subject="Sales question")
    services.update_conversation(users["admin"], sales, {"team": team(desk, "Sales").pk})
    assert listed(users["agent"]) == ["Support question"]
    assert listed(users["sales_rep"]) == ["Sales question"]
    for role in ("admin", "supervisor", "viewer"):
        assert len(listed(users[role])) == 2
    # Not only hidden from the list: every address about it answers 404.
    agent = client_as(users["agent"])
    url = f"/api/inbox/{sales.pk}"
    assert agent.get(url).status_code == agent.patch(url, {}, format="json").status_code == 404
    for action in ("reply", "notes"):
        assert agent.post(f"{url}/{action}", {"body": "x"}).status_code == 404
    client_as(users["supervisor"]).patch(url, {"assignee": str(users["supervisor"].pk)}, format="json")
    assert len(listed(users["agent"])) == 1
    assert client_as(users["agent"]).get(f"/api/inbox/{support.pk}").status_code == 200


def test_someone_in_no_team_sees_nothing_and_is_told_why(users, org):
    email_from(org)
    assert listed(users["agent"]) == []
    assert client_as(users["agent"]).get("/api/desk/home").data["no_team"] is True


def test_filters_and_search(users, desk):
    a = email_from(desk, subject="Red light", body="The router is broken")
    b = services.start_chat(desk, name="Ravi", email="ravi@mailbox.in", message="Is anyone there?")[0]
    services.update_conversation(users["agent"], a, {"tags": ["Urgent ", "urgent"], "priority": "high"})
    services.update_conversation(users["agent"], b, {"assignee": users["agent"].pk, "unread": False})
    agent = users["agent"]
    red, chat = ["Red light"], ["Is anyone there?"]
    for params, expected in (
        ({"channel": "email"}, red),
        ({"channel": "chat"}, chat),
        ({"tag": "URGENT"}, red),
        ({"priority": "high"}, red),
        ({"unread": "1"}, red),
        ({"assignee": "me"}, chat),
        ({"assignee": "none"}, red),
        ({"assignee": str(agent.pk)}, chat),
        ({"team": str(team(desk).pk)}, chat + red),
        ({"team": str(team(desk, "Sales").pk)}, []),
        ({"status": "closed"}, []),
        ({"q": "router"}, red),
        ({"q": "ravi"}, chat),
        ({"q": "ravi@mailbox.in"}, chat),
        ({"q": "zeppelin"}, []),
        ({"view": "mine"}, chat),
        ({"view": "unassigned"}, red),
    ):
        assert sorted(listed(agent, **params)) == sorted(expected), params
    assert client_as(agent).get("/api/inbox?team=nonsense").status_code == 400


def test_the_breaching_soon_view_and_the_counts(users, desk, monkeypatch):
    clock = freeze(monkeypatch)
    ticket_for(desk)
    assert listed(users["agent"], view="breaching") == []
    clock.now = ist_after(hours=3.5)
    response = client_as(users["agent"]).get("/api/inbox?view=breaching")
    assert response.data["count"] == 1
    assert response.data["results"][0]["ticket"]["sla"]["state"] == "soon"
    assert response.data["views"] == {"mine": 0, "unassigned": 1, "breaching": 1}
    assert client_as(users["agent"]).get("/api/inbox?q=CD-000001").data["count"] == 1


# ---------------------------------------------------------------- email threads
def receive(user, **values):
    body = {"from_email": "mina@mailbox.in", "subject": "Broken lamp", "body": "It broke.", **values}
    return client_as(user).post("/api/inbox/receive-email", body, format="json")


def test_an_answer_to_our_email_continues_the_conversation(users, desk):
    first = receive(users["agent"], from_name="Mina Das").data
    assert first["created"] is True
    client = client_as(users["agent"])
    assert (
        client.post(f"/api/inbox/{first['conversation']}/reply", {"body": "Which model?"}).status_code == 201
    )
    sent = EmailOutbox.objects.get(kind="customer_reply")
    assert sent.to_email == "mina@mailbox.in" and "Which model?" in sent.body
    services.update_conversation(
        users["agent"], Conversation.objects.for_org(desk).get(), {"status": "pending"}
    )
    answer = receive(users["agent"], subject=f"RE: {sent.subject}", body="The blue one").data
    assert answer == {"conversation": first["conversation"], "created": False}
    detail = client.get(f"/api/inbox/{first['conversation']}").data
    assert [m["kind"] for m in detail["messages"]] == ["incoming", "outgoing", "incoming"]
    assert detail["status"] == "open" and detail["unread"] is True
    assert detail["assignee"]["id"] == str(users["agent"].pk)  # whoever answered first has it


def test_a_stolen_reference_does_not_open_someone_elses_thread(users, stranger, desk):
    conversation = email_from(desk)
    subject = f"Re: x [ref:{conversation.thread_token}]"
    other = receive(users["agent"], from_email="thief@mailbox.in", subject=subject).data
    assert other["created"] is True and other["conversation"] != str(conversation.pk)
    # Nor from another organisation, even with the right address.
    assert receive(stranger, subject=subject).data["created"] is True
    assert conversation.messages.count() == 1


def test_a_closed_ticket_stays_closed_and_a_solved_one_opens_again(users, desk):
    ticket = ticket_for(desk)
    subject = f"Re: [ref:{ticket.conversation.thread_token}]"
    tickets.update_ticket(users["agent"], ticket, {"status": "resolved"})
    assert receive(users["agent"], subject=subject).data["created"] is False
    ticket.refresh_from_db()
    assert ticket.status == "open"
    tickets.update_ticket(users["agent"], ticket, {"status": "closed"})
    assert receive(users["agent"], subject=subject).data["created"] is True


# ---------------------------------------------------------------- internal notes
SECRET = "She is difficult, check with legal"


def test_internal_notes_never_reach_the_customer(users, desk):
    """In no email of any kind, and in nothing the chat widget can read."""
    chat, token = services.start_chat(desk, name="Ravi", email="ravi@mailbox.in", message="Hello there")
    mail = ticket_for(desk).conversation
    client = client_as(users["agent"])
    for conversation in (chat, mail):
        client.post(f"/api/inbox/{conversation.pk}/notes", {"body": SECRET})
        client.post(f"/api/inbox/{conversation.pk}/reply", {"body": "We are on it."})
    client.patch(f"/api/tickets/{mail.ticket.pk}", {"status": "resolved"}, format="json")
    seen = client_as().get("/api/public/chat", HTTP_X_CHAT_TOKEN=token)
    assert "We are on it." in seen.content.decode() and SECRET not in seen.content.decode()
    customers = EmailOutbox.objects.filter(to_email__in=["ravi@mailbox.in", "mina@mailbox.in"])
    assert customers.count() == 2
    for email in customers:
        assert SECRET not in email.body + email.html_body + email.subject
    # The team still has them, and a note does not mark the conversation as answered.
    assert SECRET in client.get(f"/api/inbox/{chat.pk}").content.decode()
    assert SECRET not in chat.preview


def test_a_note_does_not_change_the_preview_or_unread(users, desk):
    conversation = email_from(desk, body="It broke.")
    services.add_note(users["agent"], conversation, SECRET)
    conversation.refresh_from_db()
    assert conversation.preview == "It broke." and conversation.unread is True


# ---------------------------------------------------------------- changing, calls
def test_a_conversation_with_a_ticket_follows_the_ticket(users, desk):
    ticket = ticket_for(desk)
    client, url = client_as(users["agent"]), f"/api/inbox/{ticket.conversation_id}"
    assert client.patch(url, {"status": "closed"}, format="json").status_code == 400
    changed = client.patch(url, {"priority": "urgent", "tags": ["lamp"]}, format="json")
    assert changed.data["priority"] == "urgent" and changed.data["tags"] == ["lamp"]
    ticket.refresh_from_db()
    assert ticket.priority == "urgent"
    tickets.update_ticket(users["agent"], ticket, {"status": "pending"})
    assert client.get(url).data["status"] == "pending"


def test_only_people_who_can_help_are_assigned(users, stranger, desk):
    url = f"/api/inbox/{email_from(desk).pk}"
    client = client_as(users["supervisor"])
    for user, code in (("agent", 200), ("supervisor", 200), ("sales_rep", 400), ("viewer", 400)):
        response = client.patch(url, {"assignee": str(users[user].pk)}, format="json")
        assert response.status_code == code, user
    assert client.patch(url, {"assignee": str(stranger.pk)}, format="json").status_code == 400
    assert client.patch(url, {"assignee": None}, format="json").data["assignee"] is None


def test_logging_a_call(users, desk):
    contact = email_from(desk).contact
    body = {
        "contact": str(contact.pk),
        "direction": "outgoing",
        "number": "98765 43210",
        "duration_seconds": 95,
        "outcome": "answered",
        "notes": "Will send a photo",
    }
    made = client_as(users["agent"]).post("/api/calls", body, format="json")
    assert made.status_code == 201 and made.data["agent"] == users["agent"].full_name
    detail = client_as(users["agent"]).get(f"/api/inbox/{made.data['conversation']}").data
    assert detail["channel"] == "phone" and detail["calls"][0]["duration_seconds"] == 95
    assert [m["kind"] for m in detail["messages"]] == ["note"]
    # No personal data in the audit log.
    assert "98765" not in str(AuditLog.objects.get(action="calls.logged").meta)
    assert client_as(users["agent"]).post("/api/calls", {**body, "outcome": "x"}).status_code == 400


def test_a_customer_without_an_address_cannot_be_emailed(users, desk):
    from contacts.services import create_contact

    contact = create_contact(users["agent"], {"name": "Ravi", "phone": "9876543210"})
    call = services.log_call(users["agent"], contact, {"direction": "incoming", "outcome": "callback"})
    reply = client_as(users["agent"]).post(f"/api/inbox/{call.conversation_id}/reply", {"body": "Hi"})
    assert reply.status_code == 400 and "no email address" in reply.data["detail"]


# ---------------------------------------------------------------- canned responses
def test_placeholders_are_filled_in(users, desk):
    ticket = ticket_for(desk)
    row = CannedResponse.objects.for_org(desk).create(
        title="Hi",
        body="Hello {contact.first_name}, about {ticket.number}: {agent.first_name}, {business.name}",
    )
    url = f"/api/canned/{row.pk}?conversation="
    client = client_as(users["agent"])
    filled = client.get(url + str(ticket.conversation_id)).data
    assert filled == {"text": "Hello Mina, about CD-000001: Test, First Org", "empty": []}
    no_ticket = email_from(desk, "b@mailbox.in", name="Bala")
    assert client.get(url + str(no_ticket.pk)).data["empty"] == ["ticket.number"]


@pytest.mark.parametrize(
    "name,expected",
    [
        ("<b>Mina</b>", "<b>Mina</b>"),  # text here; escaped where it becomes HTML, see below
        ("{ticket.number}", "{ticket.number}"),  # filled in once, never again
        ("Mina\nBcc: all@mailbox.in", "Mina Bcc: all@mailbox.in"),
        ("https://evil.example/x", "https evil.example/x"),
    ],
)
def test_a_customers_name_is_only_text(users, desk, name, expected):
    conversation = ticket_for(desk).conversation
    conversation.contact.name = name
    text, _ = canned.fill("Hello {contact.name}!", conversation, users["agent"])
    assert text == f"Hello {expected}!"


def test_a_filled_in_response_is_escaped_in_the_email(users, desk):
    conversation = email_from(desk, name='<img src=x onerror="alert(1)">')
    text, _ = canned.fill("Hello {contact.name}", conversation, users["agent"])
    services.reply(users["agent"], conversation, text)
    page = EmailOutbox.objects.get(kind="customer_reply").html_body
    assert "<img" not in page and "&lt;img src=x" in page


def test_only_admins_change_canned_responses(users, desk):
    admin = client_as(users["admin"])
    made = admin.post("/api/canned", {"title": "Hi", "body": "Hello {contact.name}"}, format="json")
    assert made.status_code == 201
    assert admin.post("/api/canned", {"title": "Hi", "body": "Again"}, format="json").status_code == 400
    wrong = admin.post("/api/canned", {"title": "No", "body": "{contact.password}"}, format="json")
    assert wrong.status_code == 400 and "contact.password" in str(wrong.data)
    for role in ("supervisor", "agent", "sales_rep", "viewer"):
        client = client_as(users[role])
        assert client.get("/api/canned").data["results"][0]["title"] == "Hi"
        assert client.delete(f"/api/canned/{made.data['id']}").status_code == 403
    assert admin.delete(f"/api/canned/{made.data['id']}").status_code == 204


def test_emails_to_customers_name_the_business_and_fit_the_subject(users, desk):
    conversation = email_from(desk, subject="A very long subject " * 12)
    services.reply(users["agent"], conversation, "Hello.")
    email = EmailOutbox.objects.get(kind="customer_reply")
    assert len(email.subject) <= 200 and re.search(r"\[ref:[0-9a-f]{20}\]$", email.subject)
    assert "First Org" in email.body and "/profile" not in email.body  # customers have no profile
