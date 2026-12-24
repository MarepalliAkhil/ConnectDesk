"""What each rep did: per day or per week, from the attempts and follow-ups themselves."""

from collections import defaultdict
from datetime import datetime, timedelta

from calls.wallboard import percent
from teams.calendar import calendar_for

from . import services
from .models import Attempt, FollowUp, Outcome

SPANS = {"day": 14, "week": 8}


def _new() -> dict:
    return {"calls": 0, "connected": 0, "talk_seconds": 0, "conversions": 0, "due": 0, "on_time": 0}


def _finish(row: dict) -> dict:
    return {
        **row,
        "connected_percent": percent(row["connected"], row["calls"]),
        "conversion_percent": percent(row["conversions"], row["connected"]),
        "on_time_percent": percent(row["on_time"], row["due"]),
    }


def performance(user, now, period: str = "day", rep=None) -> dict:
    """{"periods": the total of every day or week, "reps": the total of every rep}. A rep sees only their
    own numbers, whatever they ask for."""
    org = user.org
    zone = calendar_for(org).zone
    today = now.astimezone(zone).date()
    if period == "week":
        first = today - timedelta(days=today.weekday()) - timedelta(weeks=SPANS["week"] - 1)
        starts = [first + timedelta(weeks=i) for i in range(SPANS["week"])]
    else:
        starts = [today - timedelta(days=i) for i in range(SPANS["day"] - 1, -1, -1)]

    def bucket(moment) -> object:
        day = moment.astimezone(zone).date()
        return day - timedelta(days=day.weekday()) if period == "week" else day

    since = datetime.combine(starts[0], datetime.min.time(), tzinfo=zone)
    attempts = services.own(
        user, Attempt.objects.for_org(org).filter(created_at__gte=since, created_at__lte=now)
    )
    planned = services.own(
        user,
        FollowUp.objects.for_org(org).filter(due_at__gte=since, due_at__lte=now).exclude(status="cancelled"),
    )
    if rep is not None:
        attempts, planned = attempts.filter(rep=rep), planned.filter(rep=rep)
    by_period: dict = defaultdict(_new)
    by_rep: dict = defaultdict(_new)
    for rep_id, at, outcome, answered, talk in attempts.values_list(
        "rep", "created_at", "outcome", "call__answered_at", "call__talk_seconds"
    ):
        for row in (by_period[bucket(at)], by_rep[rep_id]):
            row["calls"] += 1
            row["connected"] += answered is not None
            row["talk_seconds"] += talk
            row["conversions"] += outcome == Outcome.CONVERTED
    for rep_id, due, done in planned.values_list("rep", "due_at", "done_at"):
        for row in (by_period[bucket(due)], by_rep[rep_id]):
            row["due"] += 1
            row["on_time"] += done is not None and done <= due + services.ON_TIME
    names = {m.user_id: m.user.full_name for m in services.reps(org)}
    people = [
        {"id": str(pk), "name": names.get(pk, "Someone who left"), **_finish(row)}
        for pk, row in by_rep.items()
        if pk is not None
    ]
    people.sort(key=lambda p: (-p["conversions"], -p["connected"], p["name"]))
    return {
        "period": period,
        "periods": [{"start": s.isoformat(), **_finish(by_period[s])} for s in starts],
        "reps": people,
    }
