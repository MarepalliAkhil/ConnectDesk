"""Sales calling: import, campaigns, the dialer and its rules, outcomes, follow-ups, performance, masking."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from calls import engine
from calls.models import AgentState, Call, DoNotCall
from contacts.models import Contact
from contacts.services import create_contact
from core.models import AuditLog
from notifications.models import EmailOutbox, Notification
from sales import compliance, services
from sales.models import Attempt, Campaign, CampaignLead, FollowUp, Lead
from sales.scheduled import tick
from teams.models import Availability

from .conftest import client_as
from .desk import MONDAY, freeze, put_in, team

INDIA = "Asia/Kolkata"


@pytest.fixture
def clock(monkeypatch):
    return freeze(monkeypatch)


@pytest.fixture
def desk(users, org, make_user, clock):
    users["second"] = make_user(org, "sales_rep", name="Second Rep")
    put_in(team(org, "Sales"), users["sales_rep"], users["second"])
    engine.call_settings(org)
    return org


def lead(org, n=1, **values) -> Lead:
    values = {"name": f"Lead {n}", "phone": f"+91 80000 {10000 + n}", "consent_source": "Fair", **values}
    return Lead.objects.for_org(org).create(**values)


def campaign(org, *reps, leads=(), **values) -> Campaign:
    row = Campaign.objects.for_org(org).create(**{"name": "Spring", **values})
    for rep in reps:
        row.reps.create(org=org, user=rep)
    services.add_leads(row, leads)
    return row


def later(org, clock, seconds, *here):
    clock.now += timedelta(seconds=seconds)
    for person in here:
        Availability.objects.for_org(org).update_or_create(user=person, defaults={"last_seen_at": clock.now})
    engine.catch_up(org)


def talk(rep, clock, seconds=60):
    """The person called answers; the rep talks and hangs up."""
    later(rep.org, clock, 5, rep)
    attempt = services.current_attempt(rep)
    later(rep.org, clock, seconds, rep)
    with engine.open_engine(rep.org) as e:
        e.end(rep, attempt.call_id)
    return attempt


def save(rep, attempt, outcome, code=200, **values):
    response = client_as(rep).post(
        f"/api/sales/attempts/{attempt.pk}/outcome", {"outcome": outcome, **values}, format="json"
    )
    assert response.status_code == code, response.data
    return response.data


ANSWERS = {"result": "answered"}


# ---------------------------------------------------------------- import
CSV = """Full Name;Mobile;E-mail;City;Tags
Asha Rao;+91 80000 20001;asha@mailbox.in;Pune;vip|warm
Bala Iyer;80000 20002;;Goa;
;80000 20003;;;
Chand;12;;;
Dev;80000 20004;not-an-address;;
Asha Again;080000-20001;;;
Known Lead;80000 10001;;;
Known Contact;;mina@mailbox.in;;
"""


def send_csv(user, code=200, content=CSV, **body):
    response = client_as(user).post("/api/leads/import", {"content": content, **body}, format="json")
    assert response.status_code == code, response.data
    return response.data


def test_import_maps_previews_reports_and_then_imports(users, desk):
    lead(desk)
    create_contact(users["admin"], {"name": "Mina", "email": "mina@mailbox.in"})
    boss = users["supervisor"]
    preview = send_csv(boss)
    assert preview["columns"] == ["Full Name", "Mobile", "E-mail", "City", "Tags"]
    assert preview["mapping"] == {"name": 0, "phone": 1, "email": 2, "tags": 4}
    assert (preview["total"], preview["ready"], preview["imported"]) == (8, 2, 0)
    assert [(e["row"], e["message"]) for e in preview["errors"]] == [
        (4, "The name is empty."),
        (5, "The phone number is not valid."),
        (6, "The email address is not valid."),
    ]
    assert [(d["row"], d["message"]) for d in preview["duplicates"]] == [
        (7, "Twice in this file."),
        (8, "Already a lead."),
        (9, "Already a contact."),
    ]
    assert Lead.objects.for_org(desk).count() == 1  # looking changed nothing
    rep = users["sales_rep"]
    running = campaign(desk, rep)
    options = {"consent_source": "Trade fair", "source": "Fair 2026", "owner": str(rep.pk)}
    done = send_csv(boss, 201, commit=True, campaign=str(running.pk), **options)
    assert done["imported"] == 2
    asha = Lead.objects.for_org(desk).get(name="Asha Rao")
    assert (asha.tags, asha.source, asha.owner, asha.time_zone) == (["vip", "warm"], "Fair 2026", rep, INDIA)
    assert asha.consent_source == "Trade fair"
    assert CampaignLead.objects.for_org(desk).filter(campaign=running, rep=rep).count() == 2
    assert AuditLog.objects.get(action="leads.imported").meta == {"imported": 2, "left_out": 6}
    assert send_csv(boss, commit=True)["imported"] == 0  # a second time: all duplicates


def test_columns_can_be_mapped_by_hand(users, desk):
    content = "a,b,c\nX,Asha,8000020001\n"
    unknown = send_csv(users["admin"], content=content)
    assert unknown["mapping"] == {} and unknown["sample"] == [["X", "Asha", "8000020001"]]
    mapped = send_csv(users["admin"], content=content, mapping={"name": 1, "phone": 2})
    assert mapped["ready"] == 1
    for bad in ({"name": 9, "phone": 2}, {"phone": 2}, {"password": 1}, {"name": "1", "phone": 2}, [1]):
        send_csv(users["admin"], 400, content=content, mapping=bad)


@pytest.mark.parametrize("content", ["name,phone\n", "name,phone\n" + "A,8000020001\n" * 2001])
def test_files_that_cannot_be_used(users, desk, content):
    send_csv(users["admin"], 400, content=content)


def test_do_not_call_import(users, desk):
    content = "Phone,Reason\n+91 80000 10001,Asked us\n8000010001,again\nnonsense,x\n"
    response = client_as(users["supervisor"]).post("/api/dnc/import", {"content": content}, format="json")
    assert response.status_code == 201
    assert (response.data["added"], response.data["known"]) == (1, 1)
    assert response.data["errors"] == [{"row": 4, "message": "Not a phone number."}]
    assert client_as(users["sales_rep"]).get("/api/dnc").data["results"][0]["number"] == "•••••• 0001"
    no_column = client_as(users["admin"]).post("/api/dnc/import", {"content": "a,b\n1,2\n"}, format="json")
    assert no_column.status_code == 400


# ---------------------------------------------------------------- leads: who sees what
def test_reps_see_their_own_leads_with_masked_numbers(users, desk, stranger):
    rep, second = users["sales_rep"], users["second"]
    mine, theirs, listed = lead(desk, 1, owner=rep), lead(desk, 2, owner=second), lead(desk, 3)
    campaign(desk, rep, leads=[listed])
    client = client_as(rep)
    rows = client.get("/api/leads").data["results"]
    assert {r["name"] for r in rows} == {"Lead 1", "Lead 3"}
    assert next(r for r in rows if r["name"] == "Lead 1")["phone"] == "•••••• 0001"
    assert client.get(f"/api/leads/{theirs.pk}").status_code == 404
    assert client.patch(f"/api/leads/{theirs.pk}", {}, format="json").status_code == 404
    assert client.post(f"/api/leads/{theirs.pk}/call").status_code == 404
    for path in ("leads", f"leads/{mine.pk}", "campaigns", "follow-ups", "dialer", "sales/home"):
        assert "80000 1" not in client.get(f"/api/{path}").content.decode(), path
    full = client_as(users["supervisor"]).get("/api/leads").data
    assert full["count"] == 3 and "+91 80000 10001" in str(full)
    assert client_as(stranger).get("/api/leads").data["count"] == 0
    assert client_as(users["agent"]).get("/api/leads").status_code == 403


def test_adding_and_changing_leads(users, desk):
    rep = client_as(users["sales_rep"])
    body = {"name": "Asha", "phone": "80000 30001", "tags": ["VIP"], "owner": str(users["second"].pk)}
    made = rep.post("/api/leads", body, format="json")
    assert made.status_code == 201 and made.data["owner"]["id"] == str(users["sales_rep"].pk)
    assert rep.post("/api/leads", body, format="json").status_code == 400  # already a lead
    assert rep.post("/api/leads", {"name": "Nobody"}, format="json").status_code == 400
    url = f"/api/leads/{made.data['id']}"
    assert rep.patch(url, {"stage": "interested"}, format="json").data["stage"] == "interested"
    assert rep.patch(url, {"owner": str(users["second"].pk)}, format="json").status_code == 400
    assert rep.patch(url, {"time_zone": "Mars/Base"}, format="json").status_code == 400
    moved = client_as(users["admin"]).patch(url, {"owner": str(users["second"].pk)}, format="json")
    assert moved.data["owner"]["name"] == "Second Rep" and rep.get(url).status_code == 404
    support = client_as(users["admin"]).patch(url, {"owner": str(users["agent"].pk)}, format="json")
    assert support.status_code == 400


# ---------------------------------------------------------------- compliance
@pytest.mark.parametrize(
    "zone,utc,allowed",
    [
        (INDIA, "03:29", False),  # 08:59
        (INDIA, "03:30", True),  # 09:00
        (INDIA, "15:29", True),  # 20:59
        (INDIA, "15:30", False),  # 21:00
        ("America/New_York", "03:30", False),  # 22:30 the evening before
        ("America/New_York", "14:00", True),  # 09:00
        ("Asia/Tokyo", "12:00", False),  # 21:00
    ],
)
def test_calling_hours_are_those_of_the_lead(desk, zone, utc, allowed):
    now = datetime.fromisoformat(f"2026-11-30T{utc}:00+00:00")
    person = lead(desk, time_zone=zone)
    no = compliance.refusal(person, campaign(desk), now)
    assert (no is None) is allowed
    if no:
        again = no.again_at.astimezone(ZoneInfo(zone))
        assert "Outside calling hours" in no.reason and again.hour == 9 and no.again_at > now


@pytest.mark.parametrize(
    "values,reason",
    [
        ({"phone": ""}, "No phone number"),
        ({"consent_source": ""}, "No consent recorded"),
        ({"stage": "lost"}, "Already lost"),
        ({"stage": "converted"}, "Already converted"),
    ],
)
def test_who_is_never_called(users, desk, values, reason):
    person = lead(desk, owner=users["sales_rep"], **values)
    assert compliance.refusal(person, None, MONDAY).reason == reason
    refused = client_as(users["sales_rep"]).post(f"/api/leads/{person.pk}/call")
    assert refused.status_code == 400 and reason in refused.data["detail"]
    assert not Call.objects.for_org(desk).exists()
    assert AuditLog.objects.get(action="sales.call_refused").meta["reason"] == reason


def test_the_dialer_skips_with_a_reason_and_calls_the_next(users, desk, clock):
    rep = users["sales_rep"]
    people = [
        lead(desk, 1),
        lead(desk, 2, consent_source=""),
        lead(desk, 3, time_zone="America/New_York"),
        lead(desk, 4),
    ]
    DoNotCall.objects.for_org(desk).create(number="80000-10001")  # written differently, the same number
    running = campaign(desk, rep, leads=people)
    client = client_as(rep)
    assert client.post("/api/dialer", {"campaign": str(running.pk)}, format="json").status_code == 201
    data = client.post("/api/dialer/next").data
    assert data["attempt"]["lead"]["name"] == "Lead 4"
    assert [(s["name"], s["reason"].split(":")[0]) for s in data["session"]["skipped"]] == [
        ("Lead 3", "Outside calling hours"),
        ("Lead 2", "No consent recorded"),
        ("Lead 1", "On the do-not-call list"),
    ]
    numbers = list(Call.objects.for_org(desk).values_list("caller_name", flat=True))
    assert numbers == ["Lead 4"]
    entries = {e.lead.name: e for e in CampaignLead.objects.for_org(desk).select_related("lead")}
    assert entries["Lead 1"].status == entries["Lead 2"].status == "skipped"
    # New York is only asleep: it waits for nine o'clock there.
    asleep = entries["Lead 3"]
    assert asleep.status == "waiting"
    assert asleep.next_try_at == datetime.fromisoformat("2026-11-30T09:00:00-05:00")
    assert AuditLog.objects.filter(action="dialer.skipped").count() == 3


def test_a_number_put_on_the_list_later_is_not_dialled_either(users, desk, clock):
    rep, person = users["sales_rep"], lead(desk, 1, owner=users["sales_rep"])
    row = services.plan_follow_up(rep, person, {"due_at": clock.now + timedelta(hours=1)})
    assert (
        client_as(rep)
        .post("/api/dnc", {"number": person.phone, "reason": "Asked"}, format="json")
        .status_code
        == 201
    )
    for url in (f"/api/leads/{person.pk}/call", f"/api/follow-ups/{row.pk}/call"):
        refused = client_as(rep).post(url)
        assert refused.status_code == 400 and "do-not-call" in refused.data["detail"]
    by_hand = client_as(rep).post("/api/phone/dial", {"number": person.phone}, format="json")
    assert by_hand.status_code == 400 and not Call.objects.for_org(desk).exists()


# ---------------------------------------------------------------- the dialer
def test_the_loop_pause_and_resume(users, desk, clock):
    rep, client = users["sales_rep"], client_as(users["sales_rep"])
    running = campaign(desk, rep, leads=[lead(desk, n) for n in (1, 2)], script="Hi {lead.first_name}!")
    assert client.post("/api/dialer/next").status_code == 400  # not started
    client.post("/api/dialer", {"campaign": str(running.pk)}, format="json")
    services.dial_next(rep, sim=ANSWERS)
    here = client.get("/api/dialer").data
    assert here["attempt"]["script"] == "Hi Lead!" and here["attempt"]["ended"] is False
    assert client.post("/api/dialer/next").status_code == 400  # one call at a time
    attempt = talk(rep, clock)
    assert "outcome of your last call" in client.post("/api/dialer/next").data["detail"]
    save(rep, attempt, "interested", notes="Send prices")
    assert "wrap-up" in client.post("/api/dialer/next").data["detail"]
    assert (
        client.patch("/api/dialer", {"state": "paused"}, format="json").data["session"]["state"] == "paused"
    )
    later(desk, clock, 31, rep)
    assert "paused" in client.post("/api/dialer/next").data["detail"]
    client.patch("/api/dialer", {"state": "running"}, format="json")
    assert client.post("/api/dialer/next").data["attempt"]["lead"]["name"] == "Lead 2"


def test_the_next_call_may_cut_the_wrap_up_short(users, desk, clock):
    rep = users["sales_rep"]
    running = campaign(desk, rep, leads=[lead(desk, n) for n in (1, 2)])
    services.start_session(rep, running)
    services.dial_next(rep, sim=ANSWERS)
    save(rep, talk(rep, clock), "connected")
    data = client_as(rep).post("/api/dialer/next", {"now": True}, format="json").data
    assert data["attempt"]["lead"]["name"] == "Lead 2"


def test_unanswered_calls_settle_themselves_and_are_tried_again(users, desk, clock):
    rep, client = users["sales_rep"], client_as(users["sales_rep"])
    running = campaign(desk, rep, leads=[lead(desk, 1)])
    services.start_session(rep, running)
    entry = CampaignLead.objects.for_org(desk).get()
    for n, result in enumerate(("busy", "no_answer", "switched_off"), start=1):
        services.set_session(rep, "running") if n > 1 else None
        services.dial_next(rep, now=True, sim={"result": result})
        later(desk, clock, 5, rep)
        client.get("/api/dialer")
        assert Attempt.objects.for_org(desk).first().outcome == result
        entry.refresh_from_db()
        assert entry.attempts == n
        if n < 3:
            assert entry.status == "waiting" and entry.next_try_at > clock.now
            entry.next_try_at = None
            entry.save()
    assert entry.status == "done"  # three tries are enough
    assert Lead.objects.for_org(desk).get().stage == "new"
    services.set_session(rep, "running")
    assert client.post("/api/dialer/next", {"now": True}, format="json").data["session"]["state"] == "ended"


def test_who_may_start_which_campaign(users, desk, stranger):
    mine, other = campaign(desk, users["sales_rep"]), campaign(desk, users["second"], name="Other")
    client = client_as(users["sales_rep"])
    assert client.post("/api/dialer", {"campaign": str(other.pk)}, format="json").status_code == 404
    assert client.post("/api/dialer", {}, format="json").status_code == 400
    assert (
        client_as(stranger).post("/api/dialer", {"campaign": str(mine.pk)}, format="json").status_code == 404
    )
    supervisor = client_as(users["supervisor"]).post("/api/dialer", {"campaign": str(mine.pk)}, format="json")
    assert supervisor.status_code == 400  # sees it, but is not in it
    mine.active = False
    mine.save()
    assert client.post("/api/dialer", {"campaign": str(mine.pk)}, format="json").status_code == 400


# ---------------------------------------------------------------- outcomes
def answered(rep, clock, person, follow_up=None) -> Attempt:
    with engine.open_engine(rep.org) as e:
        if e.state_of(rep).state == "wrap_up":
            e.finish_wrap_up(rep)
    services.call_lead(rep, person, follow_up=follow_up, sim=ANSWERS)
    return talk(rep, clock)


@pytest.mark.parametrize(
    "outcome,before,after",
    [
        ("connected", "new", "contacted"),
        ("connected", "interested", "interested"),  # never backwards
        ("interested", "contacted", "interested"),
        ("callback", "new", "follow_up"),
        ("not_interested", "interested", "lost"),
        ("wrong_number", "new", "lost"),
        ("converted", "follow_up", "converted"),
    ],
)
def test_an_outcome_moves_the_lead(users, desk, clock, outcome, before, after):
    rep, person = users["sales_rep"], lead(desk, stage=before)
    attempt = answered(rep, clock, person)
    extra = {"callback_at": (clock.now + timedelta(hours=3)).isoformat()} if outcome == "callback" else {}
    assert save(rep, attempt, outcome, **extra)["stage"] == after
    save(rep, attempt, outcome, 400, **extra)  # once


def test_rules_can_be_changed(users, desk, clock):
    rule = {"outcome": "connected", "stage": "interested", "retry_minutes": 0, "max_attempts": 1}
    supervisor = client_as(users["supervisor"])
    assert supervisor.put("/api/sales/rules", {"rules": [rule]}, format="json").status_code == 200
    assert (
        client_as(users["sales_rep"]).put("/api/sales/rules", {"rules": [rule]}, format="json").status_code
        == 403
    )
    bad = {**rule, "stage": "famous"}
    assert supervisor.put("/api/sales/rules", {"rules": [bad]}, format="json").status_code == 400
    assert (
        save(users["sales_rep"], answered(users["sales_rep"], clock, lead(desk)), "connected")["stage"]
        == "interested"
    )


def test_outcomes_must_fit_the_call(users, desk, clock):
    rep = users["sales_rep"]
    attempt = answered(rep, clock, lead(desk))
    save(rep, attempt, "callback", 400)
    save(rep, attempt, "callback", 400, callback_at=(clock.now - timedelta(hours=1)).isoformat())
    save(rep, attempt, "famous", 400)
    save(users["second"], attempt, "connected", 404)  # somebody else's call
    save(rep, attempt, "connected")


def test_a_converted_lead_becomes_a_contact_with_its_call(users, desk, clock):
    rep, person = users["sales_rep"], lead(desk, email="asha@mailbox.in", tags=["warm"])
    save(rep, answered(rep, clock, person), "converted", notes="Signed up")
    contact = Contact.objects.for_org(desk).get()
    assert (contact.name, contact.email, contact.tags) == ("Lead 1", "asha@mailbox.in", ["warm"])
    timeline = client_as(users["admin"]).get(f"/api/contacts/{contact.pk}").data["timeline"]
    assert "Signed up" in next(r for r in timeline if r["kind"] == "call")["text"]
    person.refresh_from_db()
    assert person.contact == contact


# ---------------------------------------------------------------- follow-ups
def test_a_callback_request_becomes_a_follow_up_and_calling_settles_it(users, desk, clock):
    rep, person = users["sales_rep"], lead(desk)
    due = clock.now + timedelta(hours=2)
    save(
        rep,
        answered(rep, clock, person),
        "callback",
        callback_at=due.isoformat(),
        priority=1,
        notes="After lunch",
    )
    row = FollowUp.objects.for_org(desk).get()
    assert (row.due_at, row.priority, row.rep) == (due, 1, rep)
    listed = client_as(rep).get("/api/follow-ups?when=today").data["results"]
    assert listed[0]["note"] == "After lunch" and listed[0]["overdue"] is False
    clock.now = due + timedelta(minutes=10)
    assert client_as(rep).get("/api/follow-ups?when=today").data["results"][0]["overdue"] is True
    save(rep, answered(rep, clock, person, row), "interested")
    row.refresh_from_db()
    assert row.status == "done" and FollowUp.objects.for_org(desk).filter(status="open").count() == 0


def test_the_today_list_is_ordered_by_time_and_priority(users, desk, clock):
    rep = users["sales_rep"]
    noon = clock.now + timedelta(hours=2)
    for n, (due, priority) in enumerate(
        [(noon, 3), (noon, 1), (clock.now - timedelta(days=1), 2), (clock.now + timedelta(days=1), 1)],
        start=1,
    ):
        FollowUp.objects.for_org(desk).create(lead=lead(desk, n), rep=rep, due_at=due, priority=priority)
    FollowUp.objects.for_org(desk).create(lead=lead(desk, 9), rep=users["second"], due_at=noon)
    rows = client_as(rep).get("/api/follow-ups?when=today").data["results"]
    assert [r["lead"]["name"] for r in rows] == ["Lead 3", "Lead 2", "Lead 1"]
    assert client_as(rep).get("/api/follow-ups").data["count"] == 4
    assert client_as(users["supervisor"]).get("/api/follow-ups").data["count"] == 5


def test_a_reminder_goes_out_once(users, desk, clock):
    rep = users["sales_rep"]
    row = services.plan_follow_up(rep, lead(desk), {"due_at": clock.now + timedelta(minutes=20)})
    assert tick(clock.now)["follow_up_reminders"] == 0
    clock.now += timedelta(minutes=10)
    assert tick(clock.now)["follow_up_reminders"] == 1 and tick(clock.now)["follow_up_reminders"] == 0
    assert Notification.objects.get(kind="follow_up_due").user == rep
    assert EmailOutbox.objects.filter(kind="follow_up_due", to_email=rep.email).count() == 1
    # Moved: reminded again, once.
    client = client_as(rep)
    due = (clock.now + timedelta(hours=1)).isoformat()
    assert client.patch(f"/api/follow-ups/{row.pk}", {"due_at": due}, format="json").status_code == 200
    assert tick(clock.now)["follow_up_reminders"] == 0
    clock.now += timedelta(hours=2)
    assert tick(clock.now)["follow_up_reminders"] == 1
    client.patch(f"/api/follow-ups/{row.pk}", {"status": "cancelled"}, format="json")
    assert tick(clock.now + timedelta(days=1))["follow_up_reminders"] == 0


def test_follow_ups_of_other_reps_do_not_exist(users, desk, clock):
    theirs = FollowUp.objects.for_org(desk).create(lead=lead(desk), rep=users["second"], due_at=clock.now)
    client = client_as(users["sales_rep"])
    assert client.patch(f"/api/follow-ups/{theirs.pk}", {"status": "done"}, format="json").status_code == 404
    assert client.post(f"/api/follow-ups/{theirs.pk}/call").status_code == 404
    assert client_as(users["supervisor"]).post(f"/api/follow-ups/{theirs.pk}/call").status_code == 400
    past = {"lead": str(lead(desk, 2, owner=users["sales_rep"]).pk), "due_at": MONDAY.isoformat()}
    assert client.post("/api/follow-ups", past, format="json").status_code == 400


# ---------------------------------------------------------------- campaigns
def test_campaigns(users, desk):
    boss, rep, second = client_as(users["supervisor"]), users["sales_rep"], users["second"]
    people = [lead(desk, n) for n in range(1, 5)] + [lead(desk, 5, owner=second)]
    body = {
        "name": "Spring",
        "script": "Hello {lead.first_name}, {agent.first_name} of {business.name}.",
        "reps": [str(rep.pk), str(second.pk)],
        "leads": [str(p.pk) for p in people],
    }
    made = boss.post("/api/campaigns", body, format="json")
    assert made.status_code == 201, made.data
    assert (made.data["window_start"], made.data["window_end"]) == ("09:00", "21:00")
    assert made.data["progress"]["total"] == 5
    url = f"/api/campaigns/{made.data['id']}"
    rows = {r["lead"]["name"]: r["rep"] for r in boss.get(url).data["results"]}
    assert rows["Lead 5"] == "Second Rep"  # stays with its owner
    assert sorted(rows.values()).count("Second Rep") == 3
    mine = client_as(rep).get(url).data
    assert mine["count"] == 2 and mine["campaign"]["progress"]["total"] == 2
    # A rep leaves: their waiting leads go to the others.
    boss.patch(url, {"reps": [str(second.pk)]}, format="json")
    assert client_as(rep).get(url).status_code == 404
    assert client_as(second).get(url).data["count"] == 5
    for bad in (
        {"name": "Spring"},
        {"name": "B", "window_start": "21:00", "window_end": "09:00"},
        {"name": "B", "window_start": "9am"},
        {"name": "B", "script": "{lead.salary}"},
        {"name": "B", "reps": [str(users["agent"].pk)]},
    ):
        assert boss.post("/api/campaigns", bad, format="json").status_code == 400, bad


def test_leads_of_another_organisation_are_not_added(users, desk, stranger):
    foreign = lead(stranger.org)
    body = {"name": "Spring", "leads": [str(foreign.pk)]}
    made = client_as(users["admin"]).post("/api/campaigns", body, format="json")
    assert made.data["progress"]["total"] == 0


# ---------------------------------------------------------------- performance
def test_performance(users, desk, clock):
    rep, second = users["sales_rep"], users["second"]
    save(rep, answered(rep, clock, lead(desk, 1)), "converted")
    late = FollowUp.objects.for_org(desk).create(lead=lead(desk, 2), rep=rep, due_at=clock.now)
    save(rep, answered(rep, clock, late.lead, late), "interested")
    FollowUp.objects.for_org(desk).create(lead=lead(desk, 3), rep=rep, due_at=clock.now)  # never done
    services.call_lead(second, lead(desk, 4), sim={"result": "busy"})
    later(desk, clock, 5, second)
    services.settle_unanswered(second)
    boss = client_as(users["supervisor"]).get("/api/sales/performance").data
    assert [r["name"] for r in boss["reps"]] == [rep.full_name, "Second Rep"]
    top = boss["reps"][0]
    assert (top["calls"], top["connected"], top["talk_seconds"], top["conversions"]) == (2, 2, 122, 1)
    assert (top["connected_percent"], top["conversion_percent"], top["on_time_percent"]) == (100, 50, 50)
    assert boss["reps"][1]["connected_percent"] == 0
    assert boss["periods"][-1]["calls"] == 3 and len(boss["periods"]) == 14
    week = client_as(users["supervisor"]).get("/api/sales/performance?period=week").data
    assert week["periods"][-1]["calls"] == 3 and len(week["periods"]) == 8
    # A rep gets their own numbers, whoever they ask about.
    mine = client_as(second).get("/api/sales/performance").data
    assert [r["name"] for r in mine["reps"]] == ["Second Rep"] and mine["periods"][-1]["calls"] == 1
    nosy = client_as(second).get(f"/api/sales/performance?rep={rep.pk}").data
    assert nosy["reps"] == [] and nosy["periods"][-1]["calls"] == 0
    assert client_as(users["agent"]).get("/api/sales/performance").status_code == 403


def test_homes(users, desk, clock):
    rep = users["sales_rep"]
    campaign(desk, rep, leads=[lead(desk, n) for n in range(1, 5)])
    FollowUp.objects.for_org(desk).create(lead=lead(desk, 9), rep=rep, due_at=clock.now - timedelta(hours=1))
    mine = client_as(rep).get("/api/sales/home").data
    assert mine["leaderboard"] is None and mine["rep"]["overdue"] == 1
    assert mine["rep"]["campaigns"][0]["total"] == 4 and mine["rep"]["campaigns"][0]["percent"] == 0
    boss = client_as(users["supervisor"]).get("/api/sales/home").data
    assert boss["rep"] is None and [r["calls"] for r in boss["leaderboard"]] == [0]
    assert client_as(users["agent"]).get("/api/sales/home").data == {"rep": None, "leaderboard": None}
    phone = client_as(users["agent"]).get("/api/phone/home").data
    assert phone["me"] == {"state": "offline", "handled": 0} and phone["wallboard"] is None
    assert client_as(users["viewer"]).get("/api/phone/home").data["me"] is None
    assert client_as(users["supervisor"]).get("/api/phone/home").data["wallboard"]["waiting"] == 0


def test_a_sales_call_is_finished_with_an_outcome_not_a_disposition(users, desk, clock):
    rep = users["sales_rep"]
    attempt = answered(rep, clock, lead(desk))
    waiting = client_as(rep).get("/api/phone/me").data["to_wrap_up"]
    assert waiting["attempt"] == str(attempt.pk)
    save(rep, attempt, "connected")
    assert client_as(rep).get("/api/phone/me").data["to_wrap_up"] is None
    assert AgentState.objects.for_org(desk).get(user=rep).state == "wrap_up"


def test_a_rep_blocks_a_number_they_cannot_see(users, desk):
    person, other = lead(desk, 1, owner=users["sales_rep"]), lead(desk, 2, owner=users["second"])
    client = client_as(users["sales_rep"])
    made = client.post("/api/dnc", {"lead": str(person.pk), "reason": "Asked"}, format="json")
    assert made.status_code == 201 and made.data["number"] == "•••••• 0001"
    assert "do-not-call" in client.get(f"/api/leads/{person.pk}").data["not_callable"]
    assert client.post("/api/dnc", {"lead": str(other.pk)}, format="json").status_code == 404
    assert client.post("/api/dnc", {}, format="json").status_code == 400
    both = {"lead": str(person.pk), "number": person.phone}
    assert client.post("/api/dnc", both, format="json").status_code == 400


def test_an_unanswered_call_needs_no_wrap_up(users, desk, clock):
    rep = users["sales_rep"]
    services.call_lead(rep, lead(desk, owner=rep), sim={"result": "busy"})
    later(desk, clock, 5, rep)
    assert client_as(rep).get("/api/dialer").data["attempt"] is None
    assert AgentState.objects.for_org(desk).get(user=rep).state != "wrap_up"


def test_past_calls_without_an_inbox_line_are_in_the_history(users, desk, clock):
    contact = create_contact(users["admin"], {"name": "Mina", "phone": "+91 80000 40001"})
    call = {"provider": "simulated", "provider_ref": "x", "direction": "incoming", "status": "ended"}
    Call.objects.for_org(desk).create(**call, result="missed", contact=contact, number=contact.phone)
    timeline = client_as(users["admin"]).get(f"/api/contacts/{contact.pk}").data["timeline"]
    assert [r["title"] for r in timeline if r["kind"] == "call"] == ["Incoming call: Nobody answered"]
