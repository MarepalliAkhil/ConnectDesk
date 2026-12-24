"""The simulated call centre: menu, queues, routing, states, transfers, wrap-up, callbacks, wallboard."""

from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator

from calls import engine, ivr, wallboard
from calls.models import AgentState, AgentStateLog, Call, Callback, CallQueue, CallSettings, State
from calls.scheduled import tick
from contacts.services import create_contact
from core.models import AuditLog
from inbox.models import CallLog
from notifications.models import Notification
from teams import services as teams
from teams.models import Availability

from .conftest import client_as
from .desk import MONDAY, freeze, put_in, team

NUMBER = "+91 90000 12345"


@pytest.fixture
def clock(monkeypatch):
    return freeze(monkeypatch)


@pytest.fixture
def desk(users, org, make_user, clock):
    """Support: Anu and the agent. Billing: Bala. Sales: the sales rep. Menu keys 1, 2, 3 in that order."""
    users["anu"] = make_user(org, "agent", name="Anu")
    users["bala"] = make_user(org, "agent", name="Bala")
    put_in(team(org), users["agent"], users["anu"])
    put_in(team(org, "Billing"), users["bala"])
    put_in(team(org, "Sales"), users["sales_rep"])
    engine.queues(org)
    engine.call_settings(org)
    return org


def ready(clock, *people, state="available"):
    """These people have their page open and are available, the first for the longest."""
    for person in people:
        Availability.objects.for_org(person.org).update_or_create(
            user=person, defaults={"last_seen_at": clock.now}
        )
        with engine.open_engine(person.org) as e:
            e.choose_state(person, state)
        clock.now += timedelta(milliseconds=10)


def wait(org, clock, seconds, *here):
    """Time passes; the people in `here` keep their page open."""
    clock.now += timedelta(seconds=seconds)
    for person in here:
        Availability.objects.for_org(org).update_or_create(user=person, defaults={"last_seen_at": clock.now})
    engine.catch_up(org)


def ring(org, keys="1", number=NUMBER, **sim) -> Call:
    with engine.open_engine(org) as e:
        call = engine.simulate_incoming(e, number, keys=keys, sim=sim)
    return again(call)


def again(call) -> Call:
    return Call.objects.for_org(call.org).select_related("agent", "team", "consult").get(pk=call.pk)


def act(user, call, action, code=200, **body):
    response = client_as(user).post(f"/api/phone/calls/{call.pk}/{action}", body, format="json")
    assert response.status_code == code, response.data
    return response.data


def state(user) -> str:
    return AgentState.objects.for_org(user.org).get(user=user).state


def set_queue(org, name="Support", **values):
    CallQueue.objects.for_org(org).filter(team=team(org, name)).update(**values)


# ---------------------------------------------------------------- the menu
def tree(org, **menus):
    support = str(team(org).pk)
    main = {
        "prompt": "Welcome",
        "options": [
            {"digit": "1", "label": "Support", "action": "queue", "team": support},
            {"digit": "2", "label": "Hours", "action": "message", "text": "We open at nine."},
            {"digit": "3", "label": "More", "action": "menu", "menu": "more"},
        ],
    }
    more = {
        "prompt": "More",
        "options": [{"digit": "9", "label": "V", "action": "voicemail", "team": support}],
    }
    return {"start": "main", "menus": {"main": main, "more": more, **menus}}


def problems(org, changed) -> str:
    ids = {str(t.pk) for t in teams.teams(org)}
    return " ".join(p["message"] for p in ivr.check(changed, ids)[1])


def test_a_good_menu_is_accepted_and_the_default_one_too(desk):
    assert problems(desk, tree(desk)) == ""
    assert problems(desk, engine.call_settings(desk).ivr) == ""


@pytest.mark.parametrize(
    "change,expected",
    [
        (lambda t: t["menus"]["more"]["options"][0].update(action="menu", menu="main"), "a loop"),
        (lambda t: t["menus"]["more"]["options"][0].update(action="menu", menu="more"), "a loop"),
        (lambda t: t["menus"]["main"]["options"][0].update(action="menu", menu="more"), "already uses"),
        (lambda t: t["menus"]["main"]["options"][0].pop("team"), "needs a team"),
        (lambda t: t["menus"]["main"]["options"][0].update(team="elsewhere"), "needs a team"),
        (lambda t: t["menus"]["main"]["options"][1].update(text=" "), "Write the message"),
        (lambda t: t["menus"]["main"]["options"][2].update(menu="gone"), "does not exist"),
        (lambda t: t["menus"]["main"]["options"][0].pop("action"), "leads nowhere"),
        (lambda t: t["menus"]["main"]["options"][1].update(digit="1"), "used twice"),
        (lambda t: t["menus"]["main"]["options"][1].update(digit="#"), "0 to 9"),
        (lambda t: t["menus"]["main"].update(options=[]), "at least one option"),
        (lambda t: t["menus"]["main"].update(prompt=""), "what the caller hears"),
        (lambda t: t["menus"].update(lost={"prompt": "x", "options": []}), "No key leads"),
        (lambda t: t.update(start="nope"), "first menu"),
        (lambda t: t.pop("menus"), "not a menu"),
    ],
)
def test_a_menu_that_would_trap_a_caller_is_refused(users, desk, change, expected):
    bad = tree(desk)
    change(bad)
    assert expected in problems(desk, bad)
    before = engine.call_settings(desk).ivr
    client = client_as(users["admin"])
    assert client.put("/api/phone/ivr", {"tree": bad}, format="json").status_code == 400
    assert engine.call_settings(desk).ivr == before
    checked = client.put("/api/phone/ivr", {"tree": bad, "check": True}, format="json")
    assert checked.status_code == 200 and checked.data["problems"]


def test_keys_lead_through_the_menu(users, desk, clock):
    assert (
        client_as(users["admin"]).put("/api/phone/ivr", {"tree": tree(desk)}, format="json").status_code
        == 200
    )
    queued = ring(desk, "1")
    assert (queued.status, queued.team.name) == ("queued", "Support")
    heard = ring(desk, "2")
    assert (heard.status, heard.result) == ("ended", "message")
    voicemail = ring(desk, "39", number="+91 90000 22222")
    assert (voicemail.result, [s["digit"] for s in voicemail.ivr_path]) == ("voicemail", ["3", "9"])
    assert "Sample voicemail" in Callback.objects.for_org(desk).get(reason="voicemail").note
    lost = ring(desk, "77")  # keys that do nothing
    assert lost.status == "ivr"
    wait(desk, clock, 31)
    assert again(lost).status == "queued"  # no useful key: the default team


@pytest.mark.parametrize("rule,result,reason", [("voicemail", "voicemail", 1), ("callback", "callback", 0)])
def test_after_hours(users, desk, clock, rule, result, reason):
    CallSettings.objects.for_org(desk).update(after_hours=rule)
    ready(clock, users["agent"])
    clock.now = MONDAY + timedelta(hours=10)  # 20:00
    call = ring(desk)
    assert (call.status, call.result, call.agent) == ("ended", result, None)
    row = Callback.objects.for_org(desk).get()
    assert row.reason == "after_hours" and bool(row.note) is bool(reason)
    # Due one business hour after the desk opens again: Tuesday 10:00 in India.
    assert row.due_at.isoformat() == "2026-12-01T04:30:00+00:00"


# ---------------------------------------------------------------- queues and routing
def test_only_available_people_of_the_team_are_called(users, desk, clock):
    ready(clock, users["bala"], users["sales_rep"])
    ready(clock, users["agent"], state="break")
    call = ring(desk, "1")
    assert call.status == "queued" and call.agent is None
    ready(clock, users["anu"])  # comes back: gets the waiting call at once
    call = again(call)
    assert (call.status, call.agent) == ("ringing", users["anu"])


def test_whoever_waited_longest_gets_the_call_and_nobody_gets_two(users, desk, clock):
    ready(clock, users["anu"], users["agent"])
    first, second, third = (ring(desk, number=f"+91 90000 1000{i}") for i in range(3))
    assert first.agent == users["anu"] and second.agent == users["agent"] and third.status == "queued"


def test_queues_with_a_higher_priority_go_first(users, desk, clock):
    put_in(team(desk, "Billing"), users["anu"])
    set_queue(desk, "Billing", priority=1)
    slow, fast = ring(desk, "1", number="+91 90000 10001"), ring(desk, "2", number="+91 90000 10002")
    ready(clock, users["anu"])
    assert again(fast).agent == users["anu"] and again(slow).status == "queued"


def test_a_declined_call_goes_to_the_next_person_and_not_back(users, desk, clock):
    ready(clock, users["anu"], users["agent"])
    call = ring(desk)
    act(users["anu"], call, "decline")
    assert again(call).agent == users["agent"]
    act(users["agent"], call, "decline")
    assert again(call).status == "queued" and state(users["anu"]) == "available"
    assert AuditLog.objects.filter(action="calls.declined").count() == 2


def test_a_phone_that_rings_out_puts_the_person_on_a_break(users, desk, clock):
    ready(clock, users["anu"], users["agent"])
    call = ring(desk)
    wait(desk, clock, 21, users["anu"], users["agent"])
    assert again(call).agent == users["agent"] and state(users["anu"]) == "break"


def test_a_long_wait_overflows_once_and_then_owes_a_callback(users, desk, clock):
    set_queue(desk, max_wait_seconds=100, overflow_team=team(desk, "Billing"))
    set_queue(desk, "Billing", max_wait_seconds=50, overflow_team=team(desk))
    call = ring(desk)
    wait(desk, clock, 99)
    assert again(call).team.name == "Support"
    wait(desk, clock, 2)
    call = again(call)
    assert (call.status, call.team.name, call.overflowed) == ("queued", "Billing", True)
    wait(desk, clock, 60)  # not back to Support: overflowing happens once
    call = again(call)
    assert (call.status, call.result) == ("ended", "missed")
    row = Callback.objects.for_org(desk).get()
    assert (row.reason, row.team.name) == ("missed", "Billing")


def test_the_same_story_comes_out_when_nobody_looked_for_an_hour(desk, clock):
    set_queue(desk, max_wait_seconds=100, overflow_team=team(desk, "Billing"))
    set_queue(desk, "Billing", max_wait_seconds=50)
    call, start = ring(desk), clock.now
    wait(desk, clock, 3600)
    call = again(call)
    assert call.result == "missed" and call.ended_at == start + timedelta(seconds=150)


def test_the_overflow_team_answers(users, desk, clock):
    set_queue(desk, max_wait_seconds=30, overflow_team=team(desk, "Billing"))
    ready(clock, users["bala"])
    call = ring(desk)
    assert call.status == "queued"
    wait(desk, clock, 31, users["bala"])
    assert again(call).agent == users["bala"]


def test_a_callback_is_offered_after_a_while(users, desk, clock):
    set_queue(desk, callback_after_seconds=60)
    call, admin = ring(desk), client_as(users["admin"])
    star = {"act": "key", "key": "*"}
    assert admin.post(f"/api/phone/simulate/{call.pk}", star, format="json").status_code == 400
    wait(desk, clock, 61)
    assert admin.post(f"/api/phone/simulate/{call.pk}", star, format="json").data["result"] == "callback"
    assert Callback.objects.for_org(desk).get().reason == "requested"
    patient = ring(desk, number="+91 90000 77777", takes_callback=True)
    wait(desk, clock, 61)
    assert again(patient).result == "callback"


def test_hanging_up_owes_one_callback_however_often_they_try(users, desk, clock):
    for _ in range(2):
        call = ring(desk, gives_up_at=(clock.now + timedelta(seconds=40)).isoformat())
        wait(desk, clock, 41)
        assert again(call).result == "abandoned"
    row = Callback.objects.for_org(desk).get()
    assert (row.reason, row.times, row.status) == ("abandoned", 2, "open")
    # Hanging up in the menu asks nothing of anybody.
    only_menu = ring(
        desk, "", number="+91 90000 88888", gives_up_at=(clock.now + timedelta(seconds=5)).isoformat()
    )
    wait(desk, clock, 6)
    assert again(only_menu).result == "abandoned" and Callback.objects.for_org(desk).count() == 1


def test_talking_to_them_settles_the_callback(users, desk, clock):
    call = ring(desk)
    with engine.open_engine(desk) as e:
        e.handle_event(engine.ProviderEvent("hung_up", call.provider_ref, clock.now))
    row = Callback.objects.for_org(desk).get()
    ready(clock, users["agent"])
    act(users["agent"], ring(desk), "accept")
    row.refresh_from_db()
    assert (row.status, row.done_by) == ("done", users["agent"])


def test_calling_back_from_the_list(users, desk, clock):
    ring(desk, gives_up_at=(clock.now + timedelta(seconds=5)).isoformat())
    wait(desk, clock, 6)
    row = Callback.objects.for_org(desk).get()
    assert client_as(users["bala"]).get("/api/phone/callbacks").data["count"] == 0  # another team's
    listed = client_as(users["agent"]).get("/api/phone/callbacks").data["results"][0]
    assert listed["timer"]["state"] == "ok" and listed["timer"]["left"] == 3599
    ready(clock, users["agent"])
    dialled = client_as(users["agent"]).post("/api/phone/dial", {"callback": str(row.pk)}, format="json")
    assert dialled.status_code == 201 and dialled.data["call"]["status"] == "dialing"
    client = client_as(users["agent"])
    assert (
        client.patch(f"/api/phone/callbacks/{row.pk}", {"status": "done"}, format="json").status_code == 200
    )
    assert client.get("/api/phone/callbacks").data["count"] == 0


# ---------------------------------------------------------------- states
def test_a_call_moves_the_state_and_every_state_has_a_duration(users, desk, clock):
    agent = users["agent"]
    ready(clock, agent)
    wait(desk, clock, 60, agent)
    call = ring(desk)
    assert state(agent) == "available"
    wait(desk, clock, 5, agent)
    act(agent, call, "accept")
    assert state(agent) == "on_call"
    wait(desk, clock, 90, agent)
    act(agent, call, "end")
    assert state(agent) == "wrap_up" and again(call).talk_seconds == 90
    assert client_as(agent).get("/api/phone/me").data["wrap_up_left"] == 30
    wait(desk, clock, 29, agent)
    assert state(agent) == "wrap_up"
    wait(desk, clock, 2, agent)
    assert state(agent) == "available"
    logs = AgentStateLog.objects.for_org(desk).filter(user=agent).order_by("started_at")
    rows = [(r.state, r.ended_at and round((r.ended_at - r.started_at).total_seconds())) for r in logs]
    assert rows == [("available", 65), ("on_call", 90), ("wrap_up", 30), ("available", None)]
    entries = AuditLog.objects.filter(action="calls.state_changed", actor=agent).order_by("created_at")
    assert [(e.meta["from"], e.meta["to"], e.meta["seconds"]) for e in entries[1:3]] == [
        ("available", "on_call", 65),
        ("on_call", "wrap_up", 90),
    ]
    history = client_as(users["supervisor"]).get("/api/phone/states").data["results"]
    assert next(p for p in history if p["name"] == agent.full_name)["seconds"]["on_call"] == 90


def test_nobody_is_called_during_wrap_up(users, desk, clock):
    ready(clock, users["agent"])
    call = ring(desk)
    act(users["agent"], call, "accept")
    act(users["agent"], call, "end")
    waiting = ring(desk, number="+91 90000 10001")
    assert waiting.status == "queued"
    wait(desk, clock, 31, users["agent"])
    assert again(waiting).agent == users["agent"]


def test_the_switcher(users, desk, clock):
    client = client_as(users["agent"])
    for bad in ("on_call", "wrap_up", "asleep"):
        assert client.put("/api/phone/state", {"state": bad}, format="json").status_code == 400
    assert client.put("/api/phone/state", {"state": "available"}, format="json").data["state"] == "available"
    assert client.put("/api/phone/state", {"state": "break"}, format="json").data["state"] == "break"
    assert teams.is_away(users["agent"])  # tickets in turn skip them too
    ready(clock, users["agent"])
    assert not teams.is_away(users["agent"])
    call = ring(desk)
    act(users["agent"], call, "accept")
    # Chosen during a call: it counts after the wrap-up.
    assert client.put("/api/phone/state", {"state": "break"}, format="json").data["state"] == "on_call"
    act(users["agent"], call, "end")
    wait(desk, clock, 31, users["agent"])
    assert state(users["agent"]) == "break"


def test_a_closed_page_means_offline(users, desk, clock):
    ready(clock, users["agent"], users["anu"])
    call = ring(desk)
    act(users["agent"], call, "accept")
    wait(desk, clock, 301)
    assert state(users["anu"]) == "offline"
    wait(desk, clock, 400)
    assert state(users["agent"]) == "offline" and again(call).status == "ended"


# ---------------------------------------------------------------- during a call
def test_only_the_person_with_the_call_can_touch_it(users, desk, clock):
    ready(clock, users["agent"])
    call = ring(desk)
    act(users["anu"], call, "accept", 400)
    act(users["bala"], call, "accept", 404)  # another team: it does not exist
    act(users["agent"], call, "accept")
    for action, body in (("mute", {"on": True}), ("hold", {"on": True}), ("end", {})):
        act(users["anu"], call, action, 400, **body)
    act(users["agent"], call, "accept", 400)  # already answered


def test_mute_and_hold(users, desk, clock):
    ready(clock, users["agent"])
    call = ring(desk)
    act(users["agent"], call, "accept")
    assert act(users["agent"], call, "mute", on=True)["call"]["muted"] is True
    assert act(users["agent"], call, "hold", on=True)["call"]["on_hold"] is True
    wait(desk, clock, 20, users["agent"])
    assert act(users["agent"], call, "hold", on=False)["call"]["on_hold"] is False
    wait(desk, clock, 10, users["agent"])
    act(users["agent"], call, "end")
    assert (again(call).hold_seconds, again(call).talk_seconds) == (20, 30)


def test_a_cold_transfer_to_a_person_and_to_a_team(users, desk, clock):
    agent, bala = users["agent"], users["bala"]
    ready(clock, agent)
    call = ring(desk)
    act(agent, call, "accept")
    refused = act(agent, call, "transfer", 400, kind="cold", agent=str(bala.pk))
    assert "not available" in refused["detail"]
    ready(clock, bala)
    act(agent, call, "transfer", kind="cold", agent=str(bala.pk))
    assert again(call).agent == bala and again(call).status == "ringing" and state(agent) == "wrap_up"
    act(bala, call, "accept")
    act(bala, call, "transfer", kind="cold", team=str(team(desk, "Sales").pk))
    waiting = again(call)
    assert (waiting.status, waiting.team.name) == ("queued", "Sales")
    assert [(t["kind"], t["to"]) for t in waiting.transfers] == [("cold", "Bala"), ("cold", "Sales")]
    ready(clock, users["sales_rep"])
    assert again(call).agent == users["sales_rep"]


def test_a_transferred_caller_gets_a_whole_new_wait(users, desk, clock):
    ready(clock, users["agent"], users["bala"])
    call = ring(desk)
    act(users["agent"], call, "accept")
    wait(desk, clock, 500, users["agent"], users["bala"])
    act(users["agent"], call, "transfer", kind="cold", agent=str(users["bala"].pk))
    act(users["bala"], call, "decline")
    assert again(call).status in ("queued", "ringing")
    wait(desk, clock, 60, users["agent"], users["bala"])
    assert again(call).status != "ended"


def test_a_warm_transfer(users, desk, clock):
    agent, bala = users["agent"], users["bala"]
    ready(clock, agent, bala)
    call = ring(desk)
    act(agent, call, "accept")
    asked = act(agent, call, "transfer", kind="warm", team=str(team(desk, "Billing").pk))["call"]
    assert asked["consult"]["name"] == "Bala" and asked["on_hold"] and state(bala) == "available"
    act(agent, call, "finish-transfer", 400)  # not before Bala answered
    act(agent, call, "hold", 400, on=False)
    assert client_as(bala).get("/api/phone/me").data["consulted"] is True
    act(bala, call, "accept")
    assert state(bala) == state(agent) == "on_call"
    act(agent, call, "finish-transfer")
    after = again(call)
    assert (after.agent, after.consult, after.status, after.held_since) == (bala, None, "active", None)
    assert state(agent) == "wrap_up" and state(bala) == "on_call"


@pytest.mark.parametrize("how", ["decline", "no answer", "cancel"])
def test_a_warm_transfer_that_does_not_happen_gives_the_caller_back(users, desk, clock, how):
    agent, bala = users["agent"], users["bala"]
    ready(clock, agent, bala)
    call = ring(desk)
    act(agent, call, "accept")
    act(agent, call, "transfer", kind="warm", agent=str(bala.pk))
    if how == "decline":
        act(bala, call, "decline")
    elif how == "cancel":
        act(bala, call, "accept")
        act(agent, call, "cancel-transfer")
    else:
        wait(desk, clock, 21, agent, bala)
    after = again(call)
    assert (after.agent, after.consult, after.status, after.held_since) == (agent, None, "active", None)
    assert state(bala) == "available" and state(agent) == "on_call"


def test_a_warm_transfer_needs_somebody_free(users, desk, clock):
    ready(clock, users["agent"])
    call = ring(desk)
    act(users["agent"], call, "accept")
    refused = act(users["agent"], call, "transfer", 400, kind="warm", team=str(team(desk, "Billing").pk))
    assert "Nobody in Billing" in refused["detail"]
    act(users["agent"], call, "transfer", 400, kind="warm")
    act(users["agent"], call, "transfer", 400, kind="cold", agent=str(users["viewer"].pk))


# ---------------------------------------------------------------- calling out
def dial(user, code=201, **body):
    response = client_as(user).post("/api/phone/dial", body, format="json")
    assert response.status_code == code, response.data
    return response.data


@pytest.mark.parametrize("result", ["answered", "no_answer", "busy", "switched_off"])
def test_an_outgoing_call(users, desk, clock, result):
    agent = users["agent"]
    with engine.open_engine(desk) as e:
        call = e.dial(agent, NUMBER, sim={"result": result})
    assert state(agent) == "on_call"
    wait(desk, clock, 5, agent)
    after = again(call)
    if result == "answered":
        assert after.status == "active"
        act(agent, call, "end")
    assert again(call).result == result and state(agent) == "wrap_up"


def test_what_cannot_be_dialled(users, desk, clock):
    agent = users["agent"]
    contact = create_contact(agent, {"name": "Ravi", "email": "r@mailbox.in"})
    assert "no phone number" in dial(agent, 400, contact=str(contact.pk))["detail"]
    dial(agent, 400, number="call me")
    dial(agent, 400)
    client_as(agent).post("/api/dnc", {"number": NUMBER})  # agents may not edit the list
    client_as(users["supervisor"]).post("/api/dnc", {"number": "090000-12345"}, format="json")
    assert "do-not-call" in dial(agent, 400, number=NUMBER)["detail"]
    dial(agent, number="+91 90000 99999")
    assert "already on a call" in dial(agent, 400, number="+91 90000 99998")["detail"]


def test_click_to_call_uses_the_contacts_number(users, desk, clock):
    contact = create_contact(users["agent"], {"name": "Mina Das", "phone": NUMBER})
    call = dial(users["sales_rep"], contact=str(contact.pk))["call"]
    assert call["name"] == "Mina Das" and call["number"] == "•••••• 2345"


# ---------------------------------------------------------------- after the call
def finished_call(users, desk, clock, number=NUMBER):
    ready(clock, users["agent"])
    call = ring(desk, number=number)
    act(users["agent"], call, "accept")
    wait(desk, clock, 60, users["agent"])
    act(users["agent"], call, "end")
    return again(call)


def test_the_wrap_up_reaches_the_timeline_and_a_ticket(users, desk, clock):
    contact = create_contact(users["agent"], {"name": "Mina Das", "phone": "090000 12345"})
    call = finished_call(users, desk, clock)
    assert call.contact == contact and call.log.duration_seconds == 60
    mine = client_as(users["agent"]).get("/api/phone/me").data["to_wrap_up"]
    assert mine["id"] == str(call.pk) and mine["sample_transcript"]
    body = {"disposition": "follow_up", "notes": "Send a new cable", "create_ticket": True}
    done = act(users["agent"], call, "wrap-up", **body)
    assert done["ticket"]["number"] == "CD-000001" and done["disposition_label"] == "Follow-up needed"
    timeline = client_as(users["agent"]).get(f"/api/contacts/{contact.pk}").data["timeline"]
    entry = next(r for r in timeline if r["kind"] == "call")
    assert "Incoming call" in entry["title"] and "Send a new cable" in entry["text"]
    act(users["agent"], call, "wrap-up", **body)  # saving again adds nothing
    assert CallLog.objects.for_org(desk).count() == 1
    assert call.log.conversation.messages.count() == 1
    act(users["anu"], call, "wrap-up", 400, disposition="resolved")
    act(users["agent"], call, "wrap-up", 400, disposition="great")
    assert client_as(users["agent"]).get("/api/phone/me").data["to_wrap_up"] is None


def test_a_new_caller_can_become_a_contact(users, desk, clock):
    call = finished_call(users, desk, clock)
    assert call.contact is None and call.log is None
    act(users["agent"], call, "wrap-up", 400, disposition="resolved", create_ticket=True)
    act(users["agent"], call, "wrap-up", disposition="resolved", contact_name="Ravi Rao")
    after = Call.objects.for_org(desk).select_related("contact", "log").get(pk=call.pk)
    assert after.contact.name == "Ravi Rao" and after.contact.phone == NUMBER and after.log


def test_sales_reps_see_the_number_only_in_their_call_and_it_is_audited(users, desk, clock):
    rep = users["sales_rep"]
    contact = create_contact(users["admin"], {"name": "Mina Das", "phone": NUMBER})
    client = client_as(rep)
    ready(clock, rep)
    call = ring(desk, "3")
    client.post(f"/api/phone/calls/{call.pk}/accept")
    shown = client.post(f"/api/phone/calls/{call.pk}/reveal")
    assert shown.data == {"number": NUMBER}
    assert AuditLog.objects.get(action="phone.number_revealed").actor == rep
    client.post(f"/api/phone/calls/{call.pk}/end")
    assert client.post(f"/api/phone/calls/{call.pk}/reveal").status_code == 400
    conversation = again(call).log.conversation_id
    for path in (
        "contacts",
        f"contacts/{contact.pk}",
        "phone/calls",
        f"phone/calls/{call.pk}",
        "phone/callbacks",
        "phone/me",
        f"inbox/{conversation}",
    ):
        text = client.get(f"/api/{path}").content.decode()
        assert "12345" not in text, path
    assert "12345" in client_as(users["supervisor"]).get("/api/phone/calls").content.decode()
    assert "12345" not in str(list(AuditLog.objects.values_list("meta", flat=True)))
    # Saving a contact without touching the hidden number keeps it.
    assert (
        client.patch(f"/api/contacts/{contact.pk}", {"language": "Hindi"}, format="json").status_code == 200
    )
    contact.refresh_from_db()
    assert contact.phone == NUMBER


def test_merging_contacts_moves_their_calls(users, desk, clock):
    keep = create_contact(users["agent"], {"name": "Mina", "email": "m@mailbox.in"})
    other = create_contact(users["agent"], {"name": "Mina D", "phone": NUMBER})
    call = finished_call(users, desk, clock)
    merged = client_as(users["admin"]).post(
        f"/api/contacts/{keep.pk}/merge", {"other": str(other.pk)}, format="json"
    )
    assert merged.status_code == 200 and again(call).contact_id == keep.pk


# ---------------------------------------------------------------- the simulator and the wallboard
def test_the_simulator_makes_the_same_records_as_the_routing_path(users, desk, clock):
    """Same caller, same key: once through the button, once as bare provider events."""
    ready(clock, users["agent"], users["anu"])
    body = {"number": NUMBER, "keys": "1"}
    pressed = client_as(users["supervisor"]).post("/api/phone/simulate", body, format="json")
    assert pressed.status_code == 201
    with engine.open_engine(desk) as e:
        e.handle_event(engine.ProviderEvent("incoming", "ref-2", clock.now, number="+91 90000 54321"))
        e.handle_event(engine.ProviderEvent("digit", "ref-2", clock.now, digit="1"))
    a, b = (
        Call.objects.for_org(desk).get(pk=pressed.data["id"]),
        Call.objects.for_org(desk).get(provider_ref="ref-2"),
    )
    for field in ("direction", "status", "team_id", "ivr_path", "entered_at", "ring_started_at", "provider"):
        assert getattr(a, field) == getattr(b, field), field
    assert {a.agent, b.agent} == {users["agent"], users["anu"]}


def test_the_simulator_and_opening_hours(users, desk, clock):
    clock.now = MONDAY + timedelta(hours=12)
    client = client_as(users["supervisor"])
    assert client.get("/api/phone/simulate").data["open"] is False
    closed = client.post("/api/phone/simulate", {"number": NUMBER, "keys": "1"}, format="json")
    assert closed.data["result"] == "voicemail"
    treated = {"number": "+91 90000 1111", "keys": "1", "ignore_hours": True}
    assert client.post("/api/phone/simulate", treated, format="json").data["status"] == "queued"
    for bad in ({}, {"number": "x"}, {"number": NUMBER, "keys": "abc"}):
        assert client.post("/api/phone/simulate", bad, format="json").status_code == 400


def test_the_wallboard(users, desk, clock):
    agent = users["agent"]
    ready(clock, agent)
    quick = ring(desk)
    wait(desk, clock, 5, agent)
    act(agent, quick, "accept")
    ring(desk, number="+91 90000 10001")  # waits
    lost = ring(desk, number="+91 90000 10002", gives_up_at=(clock.now + timedelta(seconds=30)).isoformat())
    soon = ring(desk, number="+91 90000 10003", gives_up_at=(clock.now + timedelta(seconds=5)).isoformat())
    wait(desk, clock, 45, agent)
    assert again(lost).result == again(soon).result == "abandoned"
    data = client_as(users["supervisor"]).get("/api/phone/wallboard").data
    assert (data["waiting"], data["longest_wait"], data["calls_today"]) == (1, 45, 4)
    # One answered in time, one lost after 20 seconds; whoever gave up after 5 counts for neither side.
    assert data["service_level"]["percent"] == 50
    assert data["service_level"]["abandoned_percent"] == 67
    assert next(t for t in data["teams"] if t["name"] == "Support") | {} == {
        **next(t for t in data["teams"] if t["name"] == "Support"),
        "total": 4,
        "waiting": 1,
        "lost": 2,
    }
    # The supervisor is looking at the board, and is offline for calls.
    assert data["states"]["on_call"] == 1 and data["states"]["offline"] == 5
    row = next(a for a in data["agents"] if a["name"] == agent.full_name)
    assert (row["state"], row["seconds"]) == ("on_call", 45)


def test_yesterday_is_not_today(desk, clock):
    ring(desk)
    wait(desk, clock, 24 * 3600)
    assert wallboard.wallboard(desk, clock.now)["calls_today"] == 0


# ---------------------------------------------------------------- the tick
def test_the_tick_invents_calls_only_when_asked_and_open(users, desk, clock):
    assert tick(clock.now)["simulated_calls"] == 0
    CallSettings.objects.for_org(desk).update(auto_calls=True)
    assert tick(clock.now)["simulated_calls"] == 3
    assert Call.objects.for_org(desk).filter(status__in=["queued", "ivr"]).count() == 3
    assert tick(clock.now)["simulated_calls"] == 0  # three are still waiting
    clock.now = MONDAY + timedelta(hours=12)
    assert tick(clock.now)["simulated_calls"] == 0
    assert not Call.objects.for_org(desk).exclude(status="ended").exists()  # and it caught up


def test_a_late_callback_is_reported_once(users, desk, clock):
    ring(desk, gives_up_at=(clock.now + timedelta(seconds=5)).isoformat())
    wait(desk, clock, 6)
    assert tick(clock.now)["late_callbacks"] == 0
    wait(desk, clock, 3700)
    assert tick(clock.now)["late_callbacks"] == 1 and tick(clock.now)["late_callbacks"] == 0
    assert Notification.objects.get(kind="callback_late").user == users["supervisor"]


# ---------------------------------------------------------------- settings
def test_admins_change_queues_and_supervisors_read_them(users, desk):
    admin, billing = client_as(users["admin"]), str(team(desk, "Billing").pk)
    queue = {"team": str(team(desk).pk), "priority": 1, "max_wait_seconds": 60, "callback_after_seconds": 20}
    body = {"wrap_up_seconds": 45, "after_hours": "callback", "queues": [{**queue, "overflow_team": billing}]}
    changed = admin.put("/api/phone/settings", body, format="json")
    assert changed.status_code == 200 and changed.data["wrap_up_seconds"] == 45
    assert changed.data["queues"][0]["overflow_team"] == billing
    supervisor = client_as(users["supervisor"])
    assert supervisor.get("/api/phone/settings").data == changed.data
    assert supervisor.put("/api/phone/settings", body, format="json").status_code == 403
    itself = {"queues": [{**queue, "overflow_team": queue["team"]}]}
    for bad in (
        itself,
        {"wrap_up_seconds": -1},
        {"after_hours": "ignore"},
        {"queues": [{**queue, "priority": 9}]},
    ):
        assert admin.put("/api/phone/settings", bad, format="json").status_code == 400


def test_only_the_simulated_provider_can_be_chosen():
    from .test_ops import manage

    assert "must be simulated" in manage("check", TELEPHONY_PROVIDER="realphone").stderr


@pytest.mark.django_db(transaction=True)
def test_the_phone_rings_over_the_websocket(users, org):
    from config.asgi import application
    from notifications.services import issue_ws_ticket

    put_in(team(org), users["agent"])
    client_as(users["agent"]).put("/api/phone/state", {"state": "available"}, format="json")

    async def connect(user):
        ticket = await sync_to_async(issue_ws_ticket)(user)
        socket = WebsocketCommunicator(
            application, f"/ws/notifications?ticket={ticket}", headers=[(b"origin", b"https://app.test")]
        )
        assert (await socket.connect())[0]
        return socket

    def call():
        with engine.open_engine(org) as e:
            return engine.simulate_incoming(e, NUMBER, keys="1", ignore_hours=True)

    async def scenario():
        agent, other = await connect(users["agent"]), await connect(users["sales_rep"])
        made = await sync_to_async(call)()
        assert await agent.receive_json_from() == {"kind": "call_ringing", "call": str(made.pk)}
        assert await agent.receive_json_from() == {"kind": "calls_changed"}
        assert await other.receive_json_from() == {"kind": "calls_changed"}  # a hint without details
        await agent.disconnect()
        await other.disconnect()

    async_to_sync(scenario)()


def test_states_are_the_five_of_the_header():
    assert set(State.values) == {"available", "on_call", "wrap_up", "break", "offline"}
