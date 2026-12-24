"""Business time, the ticket clock, and warnings that go out once. The examples of docs/SLA.md are here."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from core.models import AuditLog
from inbox import services as inbox
from notifications.models import EmailOutbox, Notification
from teams.calendar import Calendar, check_hours
from teams.models import Holiday
from tickets import home, services, sla
from tickets.models import SlaPolicy, Ticket
from tickets.scheduled import tick

from .conftest import client_as
from .desk import MONDAY, email_from, freeze, put_in, team, ticket_for

INDIA = ZoneInfo("Asia/Kolkata")
WEEK = {str(d): ["09:00", "18:00"] for d in range(5)}
HOUR = 3600


def ist(day, hour, minute=0):
    """A moment of November or December 2026 in India; the 30th of November is a Monday (day 0)."""
    return (
        datetime(2026, 11, 30, tzinfo=INDIA) + timedelta(days=day, hours=hour, minutes=minute)
    ).astimezone(UTC)


# ---------------------------------------------------------------- the calendar
@pytest.mark.parametrize(
    "start,end,hours",
    [
        (ist(0, 10), ist(0, 12), 2),  # inside one day
        (ist(0, 7), ist(0, 10), 1),  # before opening does not count
        (ist(0, 17), ist(1, 10), 2),  # over a night
        (ist(4, 17), ist(7, 10), 2),  # Friday to Monday: the weekend does not count
        (ist(5, 10), ist(6, 20), 0),  # only the weekend
        (ist(0, 9), ist(7, 9), 45),  # a whole week
        (ist(0, 12), ist(0, 10), 0),  # backwards
    ],
)
def test_time_counts_only_while_the_desk_is_open(start, end, hours):
    assert Calendar(INDIA, WEEK).seconds_between(start, end) == hours * HOUR


@pytest.mark.parametrize(
    "start,hours,end",
    [
        (ist(0, 10), 2, ist(0, 12)),
        (ist(0, 17), 2, ist(1, 10)),
        (ist(4, 17), 2, ist(7, 10)),
        (ist(5, 12), 1, ist(7, 10)),
        (ist(0, 10), 8, ist(0, 18)),  # due exactly at closing time, not the next morning
    ],
)
def test_deadlines_skip_nights_and_weekends(start, hours, end):
    calendar = Calendar(INDIA, WEEK)
    assert calendar.after(start, hours * HOUR) == end
    assert calendar.seconds_between(start, end) == hours * HOUR


def test_a_holiday_is_a_closed_day():
    calendar = Calendar(INDIA, WEEK, frozenset({date(2026, 12, 1)}))
    assert calendar.after(ist(0, 17), 2 * HOUR) == ist(2, 10)
    assert calendar.seconds_between(ist(1, 9), ist(1, 18)) == 0
    assert not calendar.is_open(ist(1, 12)) and calendar.is_open(ist(2, 12))


def test_the_day_the_clocks_change_has_its_real_length():
    berlin = ZoneInfo("Europe/Berlin")
    calendar = Calendar(berlin, {str(d): ["00:00", "24:00"] for d in range(7)})
    start = datetime(2026, 3, 29, tzinfo=berlin)  # 23 hours long
    end = datetime(2026, 3, 30, tzinfo=berlin)
    assert calendar.seconds_between(start.astimezone(UTC), end.astimezone(UTC)) == 23 * HOUR


def test_before_is_the_way_back():
    calendar = Calendar(INDIA, WEEK)
    for hours in (1, 9, 20, 50):
        start = calendar.before(ist(8, 11), hours * HOUR)
        assert calendar.seconds_between(start, ist(8, 11)) == hours * HOUR


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"0": None},
        {"7": ["09:00", "10:00"]},
        {"0": ["10:00", "09:00"]},
        {"0": ["9", "10"]},
        {"0": "x"},
        [],
    ],
)
def test_impossible_opening_hours_are_refused(bad):
    with pytest.raises(ValueError):
        check_hours(bad)


# ---------------------------------------------------------------- the ticket clock
@pytest.fixture
def clock(monkeypatch):
    return freeze(monkeypatch)


@pytest.fixture
def desk(users, org):
    """Normal priority: first answer within 4 business hours, solution within 24."""
    put_in(team(org), users["agent"])
    return org


def state(ticket):
    ticket = Ticket.objects.for_org(ticket.org).get(pk=ticket.pk)
    return sla.clock(ticket, sla.desk_for(ticket.org))


def test_from_fine_to_soon_to_breached(desk, clock):
    ticket = ticket_for(desk)  # Monday 10:00
    assert ticket.first_due_at == ist(0, 14) and ticket.resolution_due_at == ist(2, 16)
    assert state(ticket)["first_response"] == {
        "state": "ok",
        "left": 4 * HOUR,
        "target": 4 * HOUR,
        "due_at": ist(0, 14).isoformat(),
    }
    for now, expected in (
        (ist(0, 13, 12), "ok"),  # exactly 20 percent left is not yet "under 20 percent"
        (ist(0, 13, 13), "soon"),
        (ist(0, 14), "soon"),
        (ist(0, 14, 1), "breached"),
    ):
        clock.now = now
        assert state(ticket)["first_response"]["state"] == expected, now
        rows = Ticket.objects.for_org(desk)
        assert rows.filter(sla.breaching_soon()).exists() is (expected == "soon")
        assert rows.filter(sla.breached()).exists() is (expected == "breached")
    late = state(ticket)
    assert late["state"] == "breached" and late["resolution"]["state"] == "ok"
    assert late["next"] == "first_response"  # a list shows what is late, not the later deadline


def test_an_answer_stops_the_first_clock_and_solving_the_second(users, desk, clock):
    ticket = ticket_for(desk)
    clock.now = ist(0, 11, 30)
    inbox.reply(users["agent"], ticket.conversation, "Looking into it.")
    clock.now = ist(3, 10)
    now = state(ticket)
    assert now["first_response"]["state"] == "met" and now["first_response"]["left"] == 2.5 * HOUR
    assert now["resolution"]["state"] == "breached" and now["state"] == "breached"
    services.update_ticket(users["agent"], ticket, {"status": "resolved"})
    clock.now = ist(20, 10)
    later = state(ticket)
    assert later["resolution"]["left"] == now["resolution"]["left"] and later["running"] is False


def test_an_internal_note_is_not_an_answer(users, desk, clock):
    ticket = ticket_for(desk)
    inbox.add_note(users["agent"], ticket.conversation, "Ask Ravi.")
    assert state(ticket)["first_response"]["state"] == "ok"
    ticket.refresh_from_db()
    assert ticket.first_responded_at is None and ticket.status == "new"


def test_waiting_for_the_customer_stops_the_clock(users, desk, clock):
    ticket = ticket_for(desk)
    clock.now = ist(0, 11)
    inbox.reply(users["agent"], ticket.conversation, "Which model is it?")
    services.update_ticket(users["agent"], ticket, {"status": "pending"})
    clock.now = ist(1, 11)  # nine business hours later
    waiting = state(ticket)
    assert waiting["paused"] and not waiting["running"] and waiting["state"] == "paused"
    assert waiting["resolution"]["left"] == 23 * HOUR and waiting["resolution"]["due_at"] is None
    inbox.receive(inbox.Conversation.objects.for_org(desk).get(pk=ticket.conversation_id), "The blue one.")
    ticket.refresh_from_db()
    assert ticket.status == "open"
    assert ticket.resolution_due_at == ist(3, 16)  # Wednesday 16:00, plus one working day of waiting
    assert state(ticket)["resolution"]["left"] == 23 * HOUR


def test_on_hold_does_not_stop_the_clock(users, desk, clock):
    ticket = ticket_for(desk)
    services.update_ticket(users["agent"], ticket, {"status": "on_hold"})
    clock.now = ist(0, 12)
    assert state(ticket)["resolution"]["left"] == 22 * HOUR and not state(ticket)["paused"]


def test_a_pause_after_the_deadline_does_not_undo_the_breach(users, desk, clock):
    ticket = ticket_for(desk)
    clock.now = ist(0, 16)
    services.update_ticket(users["agent"], ticket, {"status": "pending"})
    clock.now = ist(3, 16)
    assert state(ticket)["first_response"]["state"] == "breached"


def test_reopening_does_not_count_the_time_it_was_solved(users, desk, clock):
    ticket = ticket_for(desk)
    clock.now = ist(0, 12)
    services.update_ticket(users["agent"], ticket, {"status": "resolved"})
    clock.now = ist(3, 10)
    services.update_ticket(users["agent"], ticket, {"status": "open"})
    assert state(ticket)["resolution"]["left"] == 22 * HOUR


def test_a_higher_priority_brings_the_deadline_forward(users, desk, clock):
    ticket = ticket_for(desk)
    clock.now = ist(0, 11)
    ticket = services.update_ticket(users["agent"], ticket, {"priority": "urgent"})
    assert ticket.first_due_at == ist(0, 10, 30) and state(ticket)["state"] == "breached"


def test_outside_opening_hours_the_timer_stands_still(desk, clock):
    ticket = ticket_for(desk)
    clock.now = ist(0, 20)
    evening = state(ticket)
    clock.now = ist(1, 8)
    assert state(ticket)["resolution"]["left"] == evening["resolution"]["left"] and not evening["running"]


# ---------------------------------------------------------------- settings
def test_new_hours_holidays_and_targets_move_open_tickets(users, desk, clock):
    ticket = ticket_for(desk)
    client = client_as(users["admin"])
    body = {
        "holidays": [{"date": "2026-12-01", "name": "Founders' day"}],
        "targets": {"normal": {"first_response_minutes": 60, "resolution_minutes": 600}},
    }
    response = client.put("/api/desk/settings", body, format="json")
    assert response.status_code == 200, response.data
    ticket.refresh_from_db()
    assert ticket.first_due_at == ist(0, 11)
    assert ticket.resolution_due_at == ist(2, 11)  # 8 hours on Monday, closed on Tuesday, 2 on Wednesday
    assert response.data["targets"]["low"]["resolution_minutes"] == sla.DEFAULT_TARGETS["low"][1]
    assert AuditLog.objects.filter(action="desk.settings_updated", org=desk).exists()


@pytest.mark.parametrize(
    "body",
    [
        {"time_zone": "Mars/Base"},
        {"hours": {"0": ["18:00", "09:00"]}},
        {"hours": {}},
        {"targets": {"normal": {"first_response_minutes": 60, "resolution_minutes": 30}}},
        {"targets": {"extreme": {"first_response_minutes": 1, "resolution_minutes": 3}}},
        {"holidays": [{"date": "2026-12-01", "name": "A"}, {"date": "2026-12-01", "name": "B"}]},
    ],
)
def test_bad_settings_are_refused_and_change_nothing(users, desk, body):
    assert client_as(users["admin"]).put("/api/desk/settings", body, format="json").status_code == 400
    assert not Holiday.objects.for_org(desk).exists() and not SlaPolicy.objects.for_org(desk).exists()


# ---------------------------------------------------------------- the tick
def alerts():
    return sorted(Notification.objects.filter(kind__startswith="sla_").values_list("kind", "user__email"))


def test_one_warning_then_one_escalation(users, desk, clock):
    ticket = ticket_for(desk, assignee=users["agent"].pk)
    agent, supervisor = users["agent"].email, users["supervisor"].email
    assert tick(clock.now) == {"sla_warnings": 0, "sla_escalations": 0}
    clock.now = ist(0, 13, 30)
    assert tick(clock.now)["sla_warnings"] == 1 and tick(clock.now)["sla_warnings"] == 0
    assert alerts() == [("sla_warning", agent)]
    clock.now = ist(0, 14, 5)
    assert tick(clock.now)["sla_escalations"] == 1 and tick(clock.now)["sla_escalations"] == 0
    assert alerts() == [("sla_breached", supervisor), ("sla_warning", agent)]
    # Bell and email both, and the audit log has each once.
    assert EmailOutbox.objects.filter(kind="sla_breached", to_email=supervisor).count() == 1
    for action in ("sla.warned", "sla.escalated"):
        assert AuditLog.objects.filter(action=action, target_id=str(ticket.pk)).count() == 1


def test_a_deadline_missed_between_two_ticks_escalates_without_a_warning(users, desk, clock):
    ticket_for(desk, assignee=users["agent"].pk)
    clock.now = ist(0, 15)
    assert tick(clock.now) == {"sla_warnings": 0, "sla_escalations": 1}
    assert tick(clock.now) == {"sla_warnings": 0, "sla_escalations": 0}


def test_without_an_assignee_the_supervisor_is_warned(users, desk, clock):
    ticket_for(desk)
    clock.now = ist(0, 13, 30)
    tick(clock.now)
    assert alerts() == [("sla_warning", users["supervisor"].email)]


def test_nothing_is_sent_for_paused_or_solved_tickets(users, desk, clock):
    waiting, solved = ticket_for(desk), ticket_for(desk, "other@mailbox.in")
    services.update_ticket(users["agent"], waiting, {"status": "pending"})
    services.update_ticket(users["agent"], solved, {"status": "resolved"})
    clock.now = ist(10, 10)
    assert tick(clock.now) == {"sla_warnings": 0, "sla_escalations": 0}


def test_a_new_deadline_can_be_warned_about_again(users, desk, clock):
    ticket = ticket_for(desk, assignee=users["agent"].pk)
    clock.now = ist(0, 13, 30)
    tick(clock.now)
    services.update_ticket(users["agent"], ticket, {"priority": "low"})  # first answer now within 8 hours
    assert tick(clock.now)["sla_warnings"] == 0
    clock.now = ist(0, 17)
    assert tick(clock.now)["sla_warnings"] == 1


def test_the_tick_keeps_organisations_apart(users, stranger, desk, clock):
    ticket_for(stranger.org)
    clock.now = ist(0, 15)
    assert tick(clock.now)["sla_escalations"] == 1
    assert alerts() == [("sla_breached", stranger.email)]  # their admin: they have no supervisor


# ---------------------------------------------------------------- the supervisor's numbers
def test_targets_kept_today(users, desk, clock):
    assert home.compliance_today(desk, sla.desk_for(desk), MONDAY)["percent"] is None
    kept, late, nobody = (ticket_for(desk, f"c{i}@mailbox.in") for i in range(3))
    clock.now = ist(0, 12)
    inbox.reply(users["agent"], kept.conversation, "Hello.")
    clock.now = ist(0, 15)
    inbox.reply(users["agent"], late.conversation, "Sorry for the wait.")
    numbers = home.compliance_today(desk, sla.desk_for(desk), clock.now)
    assert numbers == {"kept": 1, "total": 3, "percent": 33} and nobody.first_responded_at is None
    data = client_as(users["supervisor"]).get("/api/desk/home").data
    tiles = {t["key"]: t["value"] for t in data["tiles"]}
    assert tiles["compliance"] == "33%" and tiles["answer_time"] == "3 h 30 min" and tiles["open"] == 3
    assert email_from(desk) and data["charts"][0]["points"][0] == {"x": "Support", "y": 3}
