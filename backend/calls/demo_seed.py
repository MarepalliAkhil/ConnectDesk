"""Demo menus, queues, states, past calls, callbacks and a do-not-call list.

Past calls are written directly, spread over the last two weeks of opening hours: nobody has to wait two
weeks for a chart. They have no line in the inbox; calls made in the demo do (calls/records.py)."""

import random
from datetime import timedelta

from django.utils import timezone

from contacts.models import Contact
from teams import services as teams
from teams.calendar import calendar_for

from . import engine, transcripts
from .models import (
    AgentState,
    AgentStateLog,
    Call,
    Callback,
    CallQueue,
    CallSettings,
    Direction,
    DoNotCall,
    Result,
    State,
)
from .providers.simulated import new_ref

PAST = {"bluekite": 68, "marigold": 42}  # with the sales calls of sales/demo_seed.py: 200
RESULTS = {
    Result.ANSWERED: 68,
    Result.ABANDONED: 13,
    Result.MISSED: 6,
    Result.CALLBACK: 5,
    Result.VOICEMAIL: 5,
    Result.MESSAGE: 3,
}
DISPOSITIONS = {
    "resolved": 50,
    "follow_up": 18,
    "information": 15,
    "escalated": 8,
    "sales": 6,
    "wrong_number": 3,
}
NOTES = {
    "resolved": "Solved during the call.",
    "follow_up": "Will call again after checking the account.",
    "escalated": "Passed on to the supervisor.",
}


def _menu(ctx, by_name: dict) -> dict:
    """Two levels, so that the editor has something to show."""

    def to(digit, label, team):
        return {"digit": digit, "label": label, "action": "queue", "team": str(by_name[team].pk)}

    main = [
        to("1", "Billing", "Billing"),
        {"digit": "2", "label": "Support", "action": "menu", "menu": "support"},
        to("3", "Sales", "Sales"),
        {
            "digit": "9",
            "label": "Leave a message",
            "action": "voicemail",
            "team": str(by_name["Support"].pk),
        },
    ]
    first, hint = (
        ("No connection", "Restart the box") if ctx.is_main else ("Damaged product", "Care of steel pans")
    )
    support = [
        to("1", first, "Support"),
        {
            "digit": "2",
            "label": hint,
            "action": "message",
            "text": "Switch the router off, wait one minute and switch it on again."
            if ctx.is_main
            else "Wash steel pans by hand and dry them at once.",
        },
        to("0", "Talk to a person", "Support"),
    ]
    prompt = f"Welcome to {ctx.org.name}. Press 1 for Billing, 2 for Support, 3 for Sales or 9 for a message."
    return {
        "start": "main",
        "menus": {
            "main": {"prompt": prompt, "options": main},
            "support": {
                "prompt": f"Press 1 for {first.lower()}, 2 for a tip, or 0 to talk to a person.",
                "options": support,
            },
        },
    }


def pick(rng, weights: dict):
    return rng.choices(list(weights), weights=weights.values())[0]


def seed(ctx) -> int:
    planned = PAST[ctx.business]
    if Call.objects.for_org(ctx.org).exists() or DoNotCall.objects.for_org(ctx.org).exists():
        return planned
    org, now, rng = ctx.org, timezone.now(), random.Random(ctx.business)  # noqa: S311 - the same every time
    by_name = {t.name: t for t in teams.teams(org)}
    row = engine.call_settings(org)
    CallSettings.objects.for_org(org).filter(pk=row.pk).update(ivr=_menu(ctx, by_name))
    engine.queues(org)
    lines = CallQueue.objects.for_org(org)
    lines.filter(team=by_name["Support"]).update(
        priority=1, max_wait_seconds=120, overflow_team=by_name["Billing"]
    )
    lines.filter(team=by_name["Billing"]).update(priority=2, max_wait_seconds=180)
    lines.filter(team=by_name["Sales"]).update(priority=3, max_wait_seconds=90, callback_after_seconds=30)
    _past_calls(ctx, rng, by_name, planned, now)
    _states(ctx, now)
    _callbacks(ctx, rng, by_name, now)
    for i, reason in enumerate(("Asked us on the phone", "National do-not-call register", "Wrote to us")):
        area = "60000" if ctx.is_main else "60001"
        DoNotCall.objects.for_org(org).create(
            number=f"+91 {area} {20002 + 9 * i}", reason=reason, added_by=ctx.users["supervisor"]
        )
    return planned


def _past_calls(ctx, rng, by_name, count: int, now) -> None:
    org, calendar = ctx.org, calendar_for(ctx.org)
    contacts = list(Contact.objects.for_org(org).select_related("company").order_by("created_at"))
    staff = {
        "Support": [ctx.users["agent"], ctx.users["supervisor"]],
        "Billing": [ctx.users["agent"]],
        "Sales": [ctx.users["sales_rep"]],
    }
    day = 9 * 3600
    for i in range(count):
        # The first dozen are from the last opening hours, the others go back two weeks.
        back = 600 + i * 1500 if i < 12 else day + rng.randint(0, 11 * day)
        at = calendar.before(now, back)
        name = pick(rng, {"Support": 6, "Billing": 3, "Sales": 2})
        result = Result.ANSWERED if i in (0, 1) else pick(rng, RESULTS)
        waited = timedelta(seconds=int(min(rng.expovariate(1 / 16), 100)) + 2)
        known = rng.random() < 0.75
        contact = contacts[(i * 7) % len(contacts)] if known else None
        call = Call(
            org=org,
            provider="simulated",
            provider_ref=new_ref(),
            direction=Direction.INCOMING,
            status="ended",
            result=result,
            number=contact.phone if contact else f"+91 70000 {30000 + 17 * i}",
            contact=contact,
            team=by_name[name],
            created_at=at,
            ivr_path=[{"digit": {"Billing": "1", "Support": "2", "Sales": "3"}[name], "label": name}],
        )
        if result != Result.MESSAGE and result != Result.VOICEMAIL:
            call.entered_at = call.queued_at = at + timedelta(seconds=8)
        if result == Result.ANSWERED:
            people = staff[name]
            call.agent = people[i % len(people)]
            call.answered_at = call.entered_at + waited
            call.talk_seconds = rng.randint(45, 720)
            call.ended_at = call.answered_at + timedelta(seconds=call.talk_seconds)
            call.disposition = pick(rng, DISPOSITIONS)
            call.notes = NOTES.get(call.disposition, "")
            call.wrapped_up_at = call.ended_at + timedelta(seconds=25)
            call.transcript = transcripts.sample(name, call.talk_seconds, i)
        else:
            call.ended_at = at + timedelta(seconds=8) + waited * (2 if result == Result.ABANDONED else 1)
        if call.ended_at > now:
            call.ended_at = now
        call.save()


def _states(ctx, now) -> None:
    """A morning's worth of states. Nobody is available: a call must not ring at an empty chair."""
    current = {
        "agent": State.BREAK,
        "supervisor": State.OFFLINE,
        "sales_rep": State.OFFLINE,
        "admin": State.OFFLINE,
    }
    story = [
        ("available", 70),
        ("on_call", 6),
        ("wrap_up", 1),
        ("available", 35),
        ("on_call", 9),
        ("wrap_up", 1),
    ]
    for i, (role, state) in enumerate(current.items()):
        user, since = ctx.users[role], now - timedelta(minutes=14 + 9 * i)
        rows = AgentStateLog.objects.for_org(ctx.org)
        rows.create(user=user, state=state, started_at=since)
        end = since
        if role != "admin":
            for name, minutes in reversed(story):
                start = end - timedelta(minutes=minutes + i)
                rows.create(user=user, state=name, started_at=start, ended_at=end)
                end = start
        AgentState.objects.for_org(ctx.org).create(user=user, state=state, since=since)


def _callbacks(ctx, rng, by_name, now) -> None:
    calendar = calendar_for(ctx.org)
    contacts = list(Contact.objects.for_org(ctx.org).order_by("created_at"))
    plan = [
        # reason, team, business minutes ago, known caller
        ("abandoned", "Support", 95, True),
        ("missed", "Billing", 70, True),
        ("voicemail", "Support", 52, False),
        ("requested", "Sales", 20, True),
        ("after_hours", "Support", 8, False),
    ]
    for i, (reason, team, ago, known) in enumerate(plan):
        at = calendar.before(now, ago * 60)
        contact = contacts[3 + 4 * i] if known else None
        Callback.objects.for_org(ctx.org).create(
            number=contact.phone if contact else f"+91 70000 {41000 + i}",
            contact=contact,
            team=by_name[team],
            reason=reason,
            note="Sample voicemail: “Please call me back when you can.”" if reason == "voicemail" else "",
            times=2 if i == 0 else 1,
            created_at=at,
            due_at=calendar.after(at, 3600),
            soon_at=calendar.after(at, 2880),
            alerted=True,
        )


def count(org) -> int:
    return Call.objects.for_org(org).count()
