from datetime import UTC, datetime

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator

from notifications import quiet
from notifications.models import EmailOutbox, Notification
from notifications.services import issue_ws_ticket, notify, redeem_ws_ticket

from .conftest import client_as


def test_bell_counts_and_marks_read(users):
    client = client_as(users["member"])
    for title in ("One", "Two"):
        notify(users["member"], kind="note_shared", title=title, link="/notes")
    data = client.get("/api/notifications").data
    assert data["unread_count"] == 2 and data["results"][0]["title"] == "Two"
    assert client.post(f"/api/notifications/{data['results'][0]['id']}/read").data["read"] is True
    assert client.post("/api/notifications/read-all").data["updated"] == 1
    assert client.get("/api/notifications?unread=1").data["results"] == []


def test_someone_elses_notification_cannot_be_touched(users):
    note = notify(users["member"], kind="note_shared", title="Mine")
    assert client_as(users["owner"]).post(f"/api/notifications/{note.pk}/read").status_code == 404


def test_test_notification_is_limited(users):
    client = client_as(users["viewer"])
    codes = [client.post("/api/notifications/test").status_code for _ in range(11)]
    assert codes == [201] * 10 + [429]
    assert not EmailOutbox.objects.exists()


def test_socket_tickets_work_once(users):
    ticket = issue_ws_ticket(users["member"])
    assert len(redeem_ws_ticket(ticket)) == 2
    assert redeem_ws_ticket(ticket) == [] and redeem_ws_ticket("made-up") == []


@pytest.mark.django_db(transaction=True)
def test_live_toast_reaches_only_the_right_person(users):
    from asgiref.sync import async_to_sync

    from config.asgi import application

    async def connect(user):
        ticket = await sync_to_async(issue_ws_ticket)(user)
        socket = WebsocketCommunicator(
            application, f"/ws/notifications?ticket={ticket}", headers=[(b"origin", b"https://app.test")]
        )
        connected, _ = await socket.connect()
        assert connected
        return socket

    async def scenario():
        mine, other = await connect(users["member"]), await connect(users["owner"])
        await sync_to_async(notify)(users["member"], kind="note_shared", title="Hello", link="/notes")
        message = await mine.receive_json_from()
        assert message["title"] == "Hello" and message["held"] is False
        assert await other.receive_nothing()
        no_ticket = WebsocketCommunicator(
            application, "/ws/notifications", headers=[(b"origin", b"https://app.test")]
        )
        assert (await no_ticket.connect())[0] is False
        ticket = await sync_to_async(issue_ws_ticket)(users["member"])
        elsewhere = WebsocketCommunicator(
            application, f"/ws/notifications?ticket={ticket}", headers=[(b"origin", b"https://evil.test")]
        )
        assert (await elsewhere.connect())[0] is False
        await mine.disconnect()
        await other.disconnect()

    async_to_sync(scenario)()


# ---------------------------------------------------------------- quiet hours
NIGHT = {"quiet_enabled": True, "quiet_start": "21:00", "quiet_end": "08:00", "time_zone": "Asia/Kolkata"}


@pytest.mark.parametrize(
    "utc,expected", [((15, 29), False), ((15, 30), True), ((20, 0), True), ((2, 29), True), ((2, 30), False)]
)
def test_quiet_hours_cross_midnight_in_the_persons_time_zone(utc, expected):
    now = datetime(2026, 12, 1, *utc, tzinfo=UTC)  # 21:00 in India is 15:30 UTC
    assert quiet.in_quiet_hours(quiet.from_prefs(NIGHT), now) is expected


def test_quiet_hours_are_off_until_someone_turns_them_on():
    assert quiet.from_prefs({})["quiet_enabled"] is False


@pytest.fixture
def always_quiet(settings, users):
    """Quiet hours that contain the whole test, whatever the time is now."""
    settings.QUIET_HOURS_ENABLED = True
    now = datetime.now(UTC)
    body = {
        "quiet_enabled": True,
        "quiet_start": f"{(now.hour - 1) % 24:02d}:00",
        "quiet_end": f"{(now.hour + 2) % 24:02d}:00",
        "digest_time": "00:00",
        "time_zone": "UTC",
    }
    response = client_as(users["member"]).put("/api/profile/notifications", {"quiet": body}, format="json")
    assert response.status_code == 200
    return users["member"]


def test_quiet_hours_hold_updates_but_never_account_messages(always_quiet):
    person = always_quiet
    held = notify(person, kind="note_shared", title="Can wait")
    notify(person, org=None, kind="password_changed", title="Cannot wait")
    client = client_as(person)
    data = client.get("/api/notifications").data
    assert [n["title"] for n in data["results"]] == ["Cannot wait"] and data["held_count"] == 1
    assert EmailOutbox.objects.get(subject="Can wait").next_attempt_at == held.held_until
    assert client.post("/api/notifications/release").data["released"] == 1
    assert client.get("/api/notifications").data["unread_count"] == 2


def test_one_morning_summary_counts_what_was_held(always_quiet):
    for title in ("A", "B"):
        note = notify(always_quiet, kind="note_shared", title=title)
    after = note.held_until
    assert quiet.send_digests(after) == 1 and quiet.send_digests(after) == 0
    summary = Notification.objects.get(kind="morning_summary")
    assert "Updates about your work: 2" in summary.body


@pytest.mark.parametrize("bad", [{"quiet_start": "9pm"}, {"time_zone": "Mars/B"}, {"quiet_enabled": "yes"}])
def test_bad_settings_are_refused(users, bad):
    response = client_as(users["member"]).put("/api/profile/notifications", {"quiet": bad}, format="json")
    assert response.status_code == 400
