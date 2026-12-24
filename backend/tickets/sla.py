"""The clock of a ticket (docs/SLA.md).

Two targets per priority: the first answer, and the solution. Both count business seconds since the ticket
was created, leaving out the time it waited for the customer. Everything is worked out again from the
creation time, the pauses, the calendar and the policy, so changing any of them gives the right answer; the
moments it leads to are stored on the ticket for lists and for the tick."""

from dataclasses import dataclass
from datetime import datetime

from django.db.models import Q
from django.utils import timezone

from teams.calendar import Calendar, calendar_for

from .models import DONE, SlaPolicy, Status, Ticket

SOON = 0.2  # "breaching soon": less than this share of the target is left

# Business minutes until (first answer, solution). An organisation changes them under Desk settings.
DEFAULT_TARGETS = {"urgent": (30, 240), "high": (60, 480), "normal": (240, 1440), "low": (480, 2700)}


@dataclass(frozen=True)
class Desk:
    """What the clock needs to know about an organisation, loaded once."""

    calendar: Calendar
    targets: dict  # priority: (first answer, solution) in seconds


def policies(org) -> dict[str, tuple[int, int]]:
    """Minutes per priority: the organisation's own, else the defaults."""
    rows = SlaPolicy.objects.for_org(org)
    own = {p.priority: (p.first_response_minutes, p.resolution_minutes) for p in rows}
    return {**DEFAULT_TARGETS, **own}


def desk_for(org) -> Desk:
    targets = {p: (first * 60, solve * 60) for p, (first, solve) in policies(org).items()}
    return Desk(calendar_for(org), targets)


# ---------------------------------------------------------------- arithmetic
def _pauses(ticket: Ticket) -> list[tuple[datetime, datetime | None]]:
    return [
        (datetime.fromisoformat(start), datetime.fromisoformat(end) if end else None)
        for start, end in ticket.pauses
    ]


def elapsed(calendar: Calendar, ticket: Ticket, until: datetime) -> int:
    """Business seconds from the creation to `until`, without the pauses."""
    total = calendar.seconds_between(ticket.created_at, until)
    for start, end in _pauses(ticket):
        if start < until:
            total -= calendar.seconds_between(start, min(end or until, until))
    return max(0, total)


def reaches(calendar: Calendar, ticket: Ticket, seconds: float) -> datetime | None:
    """When the ticket will have used up `seconds`. None while it is paused before that point."""
    cursor, left = ticket.created_at, seconds
    for start, end in _pauses(ticket):
        ran = calendar.seconds_between(cursor, start)
        if ran >= left:
            return calendar.after(cursor, left)
        left -= ran
        if end is None:
            return None
        cursor = end
    return calendar.after(cursor, left)


def pause(ticket: Ticket, now: datetime) -> None:
    if not is_paused(ticket):
        ticket.pauses = [*ticket.pauses, [now.isoformat(), None]]


def resume(ticket: Ticket, now: datetime) -> None:
    if is_paused(ticket):
        ticket.pauses = [*ticket.pauses[:-1], [ticket.pauses[-1][0], now.isoformat()]]


def is_paused(ticket: Ticket) -> bool:
    return bool(ticket.pauses) and ticket.pauses[-1][1] is None


def refresh(ticket: Ticket, desk: Desk, now: datetime | None = None) -> None:
    """Work out every stored moment again. Does not save."""
    now = now or timezone.now()
    ticket.first_target, ticket.resolution_target = desk.targets[ticket.priority]
    for name, target in (("first", ticket.first_target), ("resolution", ticket.resolution_target)):
        soon = reaches(desk.calendar, ticket, target * (1 - SOON))
        due = reaches(desk.calendar, ticket, target)
        setattr(ticket, f"{name}_soon_at", soon)
        setattr(ticket, f"{name}_due_at", due)
        # The deadline moved away (a lower priority, a pause): the next time it comes near counts again.
        if soon is None or soon > now:
            setattr(ticket, f"{name}_warned", False)
        if due is None or due > now:
            setattr(ticket, f"{name}_escalated", False)
    if ticket.first_responded_at:
        ticket.first_response_seconds = elapsed(desk.calendar, ticket, ticket.first_responded_at)
    ticket.resolution_seconds = (
        elapsed(desk.calendar, ticket, ticket.resolved_at) if ticket.resolved_at else None
    )


CLOCK_FIELDS = [
    *("first_target", "resolution_target", "first_soon_at", "first_due_at", "resolution_soon_at"),
    *("resolution_due_at", "first_warned", "first_escalated", "resolution_warned", "resolution_escalated"),
    *("first_response_seconds", "resolution_seconds"),
]


def refresh_open_tickets(org) -> int:
    """After the opening hours, holidays or targets changed. Solved tickets keep the result they had."""
    desk, now = desk_for(org), timezone.now()
    rows = list(Ticket.objects.for_org(org).exclude(status__in=DONE))
    for ticket in rows:
        refresh(ticket, desk, now)
    Ticket.objects.for_org(org).bulk_update(rows, CLOCK_FIELDS, batch_size=200)
    return len(rows)


# ---------------------------------------------------------------- states
def _state(target: int, used: int, done: bool) -> str:
    """met, breached, soon or ok. `used` is up to now, or up to when it was done."""
    if used > target:
        return "breached"
    if done:
        return "met"
    return "soon" if target - used < SOON * target else "ok"


def clock(ticket: Ticket, desk: Desk, now: datetime | None = None) -> dict:
    """What the page shows: per target its state, the business seconds left (negative when overdue) and the
    deadline. `running` is false while the desk is closed, the ticket waits for the customer, or it is
    solved; the page then shows a still timer."""
    now = now or timezone.now()
    paused = is_paused(ticket)
    done = ticket.is_done
    used = elapsed(desk.calendar, ticket, ticket.resolved_at if done and ticket.resolved_at else now)
    answered = ticket.first_responded_at is not None
    first_used = ticket.first_response_seconds if answered else used
    out = {
        "paused": paused,
        "running": not paused and not done and desk.calendar.is_open(now),
        "first_response": None,
        "resolution": {
            "state": _state(ticket.resolution_target, used, done),
            "left": ticket.resolution_target - used,
            "target": ticket.resolution_target,
            "due_at": ticket.resolution_due_at.isoformat() if ticket.resolution_due_at else None,
        },
    }
    # A ticket solved without an answer (a call, a merge) has no first answer to judge.
    if answered or not done:
        out["first_response"] = {
            "state": _state(ticket.first_target, first_used, answered),
            "left": ticket.first_target - first_used,
            "target": ticket.first_target,
            "due_at": ticket.first_due_at.isoformat() if ticket.first_due_at else None,
        }
    waiting = [out["first_response"]] if not answered and not done else []
    states = [t["state"] for t in (*waiting, out["resolution"])]
    # The worst of what is still running, for lists.
    out["state"] = next((s for s in ("breached", "soon", "ok") if s in states), "met")
    if out["state"] == "ok" and paused:
        out["state"] = "paused"
    # The one a list shows: the first answer until there is one, also when it is late.
    out["next"] = "first_response" if waiting else "resolution"
    return out


def breaching_soon(now=None, prefix: str = "") -> Q:
    """Open tickets whose next deadline is near and not past, as a filter."""
    return _waiting(prefix) & _either(prefix, now or timezone.now(), past=False)


def breached(now=None, prefix: str = "") -> Q:
    return _waiting(prefix) & _either(prefix, now or timezone.now(), past=True)


def _waiting(prefix: str) -> Q:
    active = [s for s in Status.values if s not in DONE]
    return Q(**{f"{prefix}status__in": active})


def _either(prefix: str, now, *, past: bool) -> Q:
    def crossed(name: str) -> Q:
        if past:
            return Q(**{f"{prefix}{name}_due_at__lt": now})
        return Q(**{f"{prefix}{name}_soon_at__lt": now}) & (
            Q(**{f"{prefix}{name}_due_at__gte": now}) | Q(**{f"{prefix}{name}_due_at": None})
        )

    return (Q(**{f"{prefix}first_responded_at": None}) & crossed("first")) | crossed("resolution")
