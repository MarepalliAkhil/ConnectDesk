"""The supervisor's live numbers. "Today" is the business's own day."""

from datetime import datetime

from django.db.models import Count, F, Q
from django.db.models.functions import Extract

from teams import services as teams
from teams.calendar import calendar_for

from .engine import call_settings, queues
from .models import LIVE, AgentState, Call, Callback, CallStatus, Direction, Result, State


def day_start(calendar, now) -> datetime:
    return datetime.combine(calendar.local_date(now), datetime.min.time(), tzinfo=calendar.zone)


def percent(part: int, whole: int) -> int | None:
    return round(100 * part / whole) if whole else None


def service_level(calls, seconds: int) -> dict:
    """Of the callers who wanted a person, how many got one within `seconds`. Somebody who gives up sooner
    than that counts for neither side."""
    wait = Extract(F("answered_at") - F("entered_at"), "epoch")
    gave_up = Extract(F("ended_at") - F("entered_at"), "epoch")
    rows = calls.filter(direction=Direction.INCOMING).exclude(entered_at=None)
    answered = rows.exclude(answered_at=None).annotate(wait=wait)
    lost = rows.filter(answered_at=None, status=CallStatus.ENDED)
    late = lost.annotate(wait=gave_up).filter(wait__gt=seconds).count()
    in_time, total = answered.filter(wait__lte=seconds).count(), answered.count() + late
    abandoned = lost.filter(result=Result.ABANDONED).count()
    offered = answered.count() + lost.count()
    return {
        "seconds": seconds,
        "percent": percent(in_time, total),
        "answered": answered.count(),
        "abandoned": abandoned,
        "abandoned_percent": percent(abandoned, offered),
    }


def summary(org, now) -> dict:
    settings, calendar = call_settings(org), calendar_for(org)
    today = Call.objects.for_org(org).filter(created_at__gte=day_start(calendar, now), created_at__lte=now)
    waiting = Call.objects.for_org(org).filter(status__in=[CallStatus.QUEUED, CallStatus.RINGING])
    waiting = waiting.filter(direction=Direction.INCOMING)
    first = waiting.order_by("entered_at").values_list("entered_at", flat=True).first()
    owed = Callback.objects.for_org(org).filter(status="open")
    return {
        "waiting": waiting.count(),
        "longest_wait": max(0, int((now - first).total_seconds())) if first else 0,
        "open": calendar.is_open(now),
        "service_level": service_level(today, settings.service_level_seconds),
        "calls_today": today.count(),
        "callbacks_open": owed.count(),
        "callbacks_late": owed.filter(due_at__lt=now).count(),
    }


def agents(org, now) -> list[dict]:
    """Everybody who may take calls, with their state and for how long."""
    states = {s.user_id: s for s in AgentState.objects.for_org(org)}
    live: dict = {}
    for call in Call.objects.for_org(org).filter(status__in=LIVE).exclude(agent=None):
        live[call.agent_id] = call.status
    names: dict = {}
    for team in teams.teams(org).prefetch_related("members"):
        for member in team.members.all():
            names.setdefault(member.user_id, []).append(team.name)
    out = []
    for m in teams.workers(org).select_related("user").order_by("user__full_name"):
        row = states.get(m.user_id)
        state = row.state if row else State.OFFLINE
        out.append(
            {
                "id": str(m.user_id),
                "name": m.user.full_name,
                "teams": names.get(m.user_id, []),
                "state": state,
                "ringing": live.get(m.user_id) == CallStatus.RINGING,
                "seconds": max(0, int((now - row.since).total_seconds())) if row else None,
            }
        )
    order = list(State.values)
    return sorted(out, key=lambda a: (order.index(a["state"]), a["name"]))


def wallboard(org, now) -> dict:
    start = day_start(calendar_for(org), now)
    today = Call.objects.for_org(org).filter(created_at__gte=start, created_at__lte=now)
    counts = {
        row["team"]: row
        for row in today.order_by()
        .values("team")
        .annotate(
            total=Count("pk"),
            answered=Count("pk", filter=Q(result=Result.ANSWERED)),
            lost=Count("pk", filter=Q(result__in=[Result.ABANDONED, Result.MISSED])),
        )
    }
    waiting = Call.objects.for_org(org).filter(status=CallStatus.QUEUED).order_by()
    lines = dict(waiting.values_list("team").annotate(n=Count("pk")))
    found = queues(org)
    people = agents(org, now)
    return {
        **summary(org, now),
        "teams": [
            {
                "id": str(t.pk),
                "name": t.name,
                "priority": found[t.pk].priority if t.pk in found else 3,
                "waiting": lines.get(t.pk, 0),
                **{k: counts.get(t.pk, {}).get(k, 0) for k in ("total", "answered", "lost")},
            }
            for t in teams.teams(org)
        ],
        "states": {s: sum(a["state"] == s for a in people) for s in State.values},
        "agents": people,
    }
