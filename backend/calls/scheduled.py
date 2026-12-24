"""Every 15 minutes: catch up with the clock, tell supervisors about late callbacks, and in demo mode
invent a few calls. All organisations: tests/test_org_scoping.py lists this file."""

import random
from datetime import timedelta

from django.db.models import Q

FEW = 3


def tick(now) -> dict:
    from orgs.models import Organisation

    from .models import LIVE, AgentState, Call, Callback, CallSettings, State

    moving = set(Call.everything.filter(status__in=LIVE).values_list("org", flat=True))
    moving |= set(AgentState.everything.exclude(state=State.OFFLINE).values_list("org", flat=True))
    auto = set(CallSettings.everything.filter(auto_calls=True).values_list("org", flat=True))
    late = list(
        Callback.everything.filter(status="open", alerted=False, due_at__lt=now).values_list("pk", "org")
    )
    ids = moving | auto | {org for _, org in late}
    if not ids:
        return {"simulated_calls": 0, "late_callbacks": 0}
    orgs = Organisation.objects.in_bulk(ids)
    from .engine import catch_up

    for pk in moving:
        catch_up(orgs[pk], now)
    made = sum(invent_calls(orgs[pk], now) for pk in auto)
    told = sum(_tell_late(orgs[org], pk) for pk, org in late)
    return {"simulated_calls": made, "late_callbacks": told}


def invent_calls(org, now) -> int:
    """A few invented callers during opening hours, through the same door as every other call."""
    from contacts.models import Contact
    from teams.calendar import calendar_for

    from .engine import open_engine, simulate_incoming
    from .models import LIVE, Call

    waiting = Call.objects.for_org(org).filter(status__in=LIVE).count()
    if not calendar_for(org).is_open(now) or waiting >= FEW:
        return 0
    people = list(Contact.objects.for_org(org).filter(~Q(phone_bidx=""))[:200])
    made = 0
    for _ in range(FEW - waiting):
        known = random.random() < 0.7 and people  # noqa: S311 - a demo
        number = random.choice(people).phone if known else f"+91 70000 {random.randint(10000, 99999)}"  # noqa: S311
        with open_engine(org, now) as e:
            patience = random.randint(40, 200)  # noqa: S311
            sim = {
                "gives_up_at": (now + timedelta(seconds=patience)).isoformat(),
                "takes_callback": random.random() < 0.3,  # noqa: S311
            }
            keys = str(random.randint(1, 3))  # noqa: S311
            simulate_incoming(e, number, keys=keys, sim=sim)
        made += 1
    return made


def _tell_late(org, pk) -> int:
    """Once per callback, to those who watch over the teams."""
    from django.db import transaction

    from notifications.services import notify
    from tickets.services import supervisors

    from .models import Callback

    with transaction.atomic():
        rows = Callback.objects.for_org(org).select_for_update(of=("self",)).select_related("team")
        row = rows.filter(pk=pk, status="open", alerted=False).first()
        if row is None:
            return 0
        for person in supervisors(org):
            notify(
                person,
                org=org,
                kind="callback_late",
                title=f"A callback in {row.team.name} is late",
                body=f"{row.get_reason_display()}. Calls so far: {row.times}.",
                link="/calls?tab=callbacks",
            )
        row.alerted = True
        row.save(update_fields=["alerted"])
    return 1
