"""The public contact form and the chat widget: spam protection, limits, whose business it is, live chat."""

import time

import pytest
from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from rest_framework.test import APIClient

from contacts.models import Contact
from inbox import services
from inbox.models import Conversation, Message
from notifications.models import EmailOutbox, Notification
from teams.services import desk_settings
from tickets.models import Ticket

from .conftest import client_as
from .desk import put_in, team

FORM, CHAT = "/api/public/contact", "/api/public/chat"


@pytest.fixture
def desk(users, org):
    put_in(team(org), users["agent"])
    return org


def send(path, client=None, **changes):
    body = {
        "name": "Mina Das",
        "email": "mina@mailbox.in",
        "subject": "Broken lamp",
        "message": "It broke this morning.",
        "started_at": str((time.time() - 10) * 1000),
        **changes,
    }
    return (client or APIClient()).post(path, body, format="json")


def test_the_form_makes_a_ticket_and_confirms_it(desk):
    response = send(FORM, team=str(team(desk, "Billing").pk))
    assert response.status_code == 202 and "CD-" not in str(response.data)
    ticket = Ticket.objects.for_org(desk).get()
    assert ticket.team.name == "Billing" and ticket.conversation.channel == "form"
    email = EmailOutbox.objects.get(kind="ticket_received")
    assert ticket.code in email.body
    # The form cannot be used to send a text of one's own to a stranger.
    assert "It broke" not in email.body and "Mina" not in email.body and "Broken" not in email.subject


@pytest.mark.parametrize("path", [FORM, CHAT])
@pytest.mark.parametrize(
    "bad",
    [
        {"name": "M"},
        {"email": "nonsense"},
        {"message": ""},
        {"message": "x" * 5001},
        {"team": "00000000-0000-4000-8000-000000000000"},
    ],
)
def test_bad_input_is_refused(desk, path, bad):
    assert send(path, **bad).status_code == 400
    assert not Conversation.objects.for_org(desk).exists()


@pytest.mark.parametrize("path", [FORM, CHAT])
def test_robots_get_a_friendly_answer_and_nothing_happens(desk, path):
    for change in ({"website": "http://spam"}, {"started_at": str(time.time() * 1000)}, {"started_at": ""}):
        response = send(path, **change)
        assert response.status_code == 202 and "token" not in response.data
    assert not Contact.objects.for_org(desk).exists() and not EmailOutbox.objects.exists()


def test_the_form_is_rate_limited(desk):
    assert [send(FORM).status_code for _ in range(6)] == [202] * 5 + [429]


def test_starting_and_writing_in_chats_is_rate_limited(desk):
    answers = [send(CHAT) for _ in range(11)]
    assert [a.status_code for a in answers] == [201] * 10 + [429]
    token = answers[0].data["token"]
    write = [APIClient().post(CHAT, {"body": "Hi"}, HTTP_X_CHAT_TOKEN=token).status_code for _ in range(21)]
    assert write == [201] * 20 + [429]
    assert APIClient().get(CHAT, HTTP_X_CHAT_TOKEN=token).status_code == 200  # reading is not


def test_which_business_a_page_is_for(desk, stranger, settings):
    assert APIClient().get("/api/public/desk").status_code == 404  # two businesses, and none named
    key = desk_settings(stranger.org).public_key
    assert APIClient().get(f"/api/public/desk?desk={key}").data["name"] == "Second Org"
    assert send(FORM, desk=key).status_code == 202
    assert Ticket.objects.for_org(stranger.org).count() == 1 and not Ticket.objects.for_org(desk).exists()
    assert send(FORM, desk="nonsense").status_code == 404
    other_team = str(team(desk).pk)
    assert send(FORM, desk=key, team=other_team).status_code == 400
    settings.DEMO_MODE = True
    desk.is_demo = True
    desk.save()
    assert APIClient().get("/api/public/desk").data["name"] == "First Org"


def test_a_visitor_cannot_rename_an_existing_contact(desk):
    send(FORM)
    send(FORM, name="Somebody Else")
    assert Contact.objects.for_org(desk).get().name == "Mina Das"


# ---------------------------------------------------------------- chat
def test_a_chat_from_both_sides(users, desk):
    started = send(CHAT)
    token = started.data["token"]
    assert started.data["messages"][0]["body"] == "It broke this morning."
    conversation = Conversation.objects.for_org(desk).get()
    assert conversation.visitor_hash and token not in conversation.visitor_hash
    assert Notification.objects.get(kind="chat_waiting").user == users["agent"]
    client_as(users["agent"]).post(f"/api/inbox/{conversation.pk}/reply", {"body": "Hello Mina"})
    APIClient().post(CHAT, {"body": "Thank you"}, HTTP_X_CHAT_TOKEN=token)
    seen = APIClient().get(CHAT, HTTP_X_CHAT_TOKEN=token).data
    assert [(m["from"], m["body"]) for m in seen["messages"]] == [
        ("visitor", "It broke this morning."),
        ("team", "Hello Mina"),
        ("visitor", "Thank you"),
    ]
    assert seen["messages"][1]["author"] == "Test"  # a first name, nothing more
    assert users["agent"].email not in str(seen)
    assert not EmailOutbox.objects.filter(kind="customer_reply").exists()  # answered in the window


def test_the_assignee_hears_once_until_they_look(users, desk):
    send(CHAT)
    chat = Conversation.objects.for_org(desk).get()
    services.update_conversation(users["agent"], chat, {"assignee": users["agent"].pk, "unread": False})
    told = Notification.objects.filter(kind="customer_replied", user=users["agent"])
    for _ in range(3):
        services.receive(chat, "Hello?")
    assert told.count() == 1
    services.update_conversation(users["agent"], chat, {"unread": False})
    services.receive(chat, "Still there?")
    assert told.count() == 2


def test_a_chat_needs_its_own_secret(desk):
    send(CHAT)
    for token in ("", "made-up", "x" * 500):
        assert APIClient().get(CHAT, HTTP_X_CHAT_TOKEN=token).status_code == 404
    assert APIClient().post(f"{CHAT}/socket").status_code == 404


def test_a_merged_chat_shows_the_visitor_nothing_of_the_other_conversation(users, desk):
    """Whoever opens a chat types an address nobody checked, so a merge must not open the real owner's."""
    from tickets.services import merge_tickets, open_ticket

    from .desk import ticket_for

    real = ticket_for(desk)
    services.receive(real.conversation, "My card ends in 42")
    token = send(CHAT).data["token"]
    chat = Conversation.objects.for_org(desk).get(channel="chat")
    merge_tickets(users["agent"], real, open_ticket(users["agent"], chat, {}))
    assert APIClient().get(CHAT, HTTP_X_CHAT_TOKEN=token).status_code == 404


def test_a_closed_ticket_ends_the_chat(users, desk):
    from tickets.services import open_ticket, update_ticket

    token = send(CHAT).data["token"]
    ticket = open_ticket(users["agent"], Conversation.objects.for_org(desk).get(), {})
    update_ticket(users["agent"], ticket, {"status": "closed"})
    assert APIClient().get(CHAT, HTTP_X_CHAT_TOKEN=token).data["ended"] is True
    assert APIClient().post(CHAT, {"body": "Hello?"}, HTTP_X_CHAT_TOKEN=token).status_code == 409
    assert Message.objects.for_org(desk).count() == 1


@pytest.mark.django_db(transaction=True)
def test_live_messages_reach_the_visitor_and_the_team(users, desk):
    from config.asgi import application
    from notifications.services import issue_ws_ticket

    token = send(CHAT).data["token"]
    conversation = Conversation.objects.for_org(desk).get()

    def visitor_ticket():
        return APIClient().post(f"{CHAT}/socket", HTTP_X_CHAT_TOKEN=token).data["ticket"]

    async def connect(ticket):
        socket = WebsocketCommunicator(
            application, f"/ws/notifications?ticket={ticket}", headers=[(b"origin", b"https://app.test")]
        )
        assert (await socket.connect())[0]
        return socket

    async def scenario():
        visitor = await connect(await sync_to_async(visitor_ticket)())
        agent = await connect(await sync_to_async(issue_ws_ticket)(users["agent"]))
        outsider = await connect(await sync_to_async(issue_ws_ticket)(users["sales_rep"]))
        await sync_to_async(services.add_note)(users["agent"], conversation, "Between us")
        assert (await agent.receive_json_from())["kind"] == "desk_changed"
        assert await visitor.receive_nothing()  # a note is not even hinted at
        await sync_to_async(services.reply)(users["agent"], conversation, "Hello Mina")
        message = await visitor.receive_json_from()
        assert message["kind"] == "chat_message" and message["message"]["body"] == "Hello Mina"
        update = await agent.receive_json_from()
        assert update == {"kind": "desk_changed", "conversation": str(conversation.pk)}
        assert await outsider.receive_nothing()  # another team
        for socket in (visitor, agent, outsider):
            await socket.disconnect()

    async_to_sync(scenario)()
