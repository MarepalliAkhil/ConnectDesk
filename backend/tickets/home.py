"""The home page. Everyone sees their own work; whoever sees every team also gets the overview."""

from datetime import datetime, timedelta

from django.db.models import Avg, Count, F, Q
from django.utils import timezone

from core.policy import can
from inbox.models import Channel, ConversationStatus
from inbox.services import visible_conversations
from teams import services as teams

from . import sla
from .models import DONE, Survey, Ticket
from .services import visible_tickets

LIST = 8


def _tile(key: str, label: str, value, link: str = "") -> dict:
    return {"key": key, "label": label, "value": value, "link": link}


def _ticket_rows(rows, desk) -> list[dict]:
    return [
        {
            "id": str(t.pk),
            "title": f"{t.code} {t.subject}",
            "text": f"{t.contact.name} · {t.assignee.full_name if t.assignee else 'Unassigned'}",
            "link": f"/tickets/{t.pk}",
            "priority": t.priority,
            "sla": sla.clock(t, desk),
        }
        for t in rows[:LIST]
    ]


def waiting_chats(user):
    """Chats nobody has taken yet."""
    return visible_conversations(user).filter(
        channel=Channel.CHAT, status=ConversationStatus.OPEN, assignee=None, merged_into=None
    )


def start_of_today(calendar, now) -> datetime:
    return datetime.combine(calendar.local_date(now), datetime.min.time(), tzinfo=calendar.zone)


def compliance_today(org, desk, now) -> dict:
    """Of the targets that were decided today, how many were kept. Decided means: answered or solved today,
    or the deadline passed today with nothing done."""
    start = start_of_today(desk.calendar, now)
    rows = Ticket.objects.for_org(org).filter(merged_into=None)
    kept = missed = 0
    for done_at, used, target, due_at in (
        ("first_responded_at", "first_response_seconds", "first_target", "first_due_at"),
        ("resolved_at", "resolution_seconds", "resolution_target", "resolution_due_at"),
    ):
        done_today = Q(**{f"{done_at}__gte": start, f"{done_at}__lte": now})
        late = Q(**{f"{done_at}": None, f"{due_at}__gte": start, f"{due_at}__lt": now})
        if done_at == "first_responded_at":
            late &= ~Q(status__in=DONE)
        kept += rows.filter(done_today, **{f"{used}__lte": F(target)}).count()
        missed += rows.filter(done_today, **{f"{used}__gt": F(target)}).count() + rows.filter(late).count()
    total = kept + missed
    return {"kept": kept, "total": total, "percent": round(100 * kept / total) if total else None}


def duration(seconds: float | None) -> str:
    if seconds is None:
        return "–"
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min"


def overview(user, desk, now) -> dict:
    """Open by team, and how the desk is doing."""
    org = user.org
    tickets = Ticket.objects.for_org(org)
    active = tickets.exclude(status__in=DONE)
    recent = tickets.filter(first_responded_at__gte=now - timedelta(days=7), merged_into=None)
    answer_time = recent.aggregate(v=Avg("first_response_seconds"))["v"]
    month = Survey.objects.for_org(org).filter(answered_at__gte=now - timedelta(days=30))
    rating = month.aggregate(v=Avg("rating"), n=Count("pk"))
    kept = compliance_today(org, desk, now)
    by_team = dict(active.order_by().values_list("team").annotate(n=Count("pk")))
    return {
        "tiles": [
            _tile("open", "Open tickets", active.count(), "/tickets?view=open"),
            _tile(
                "unassigned", "Unassigned", active.filter(assignee=None).count(), "/tickets?view=unassigned"
            ),
            _tile(
                "compliance", "Targets kept today", "–" if kept["percent"] is None else f"{kept['percent']}%"
            ),
            _tile("answer_time", "Average first response, 7 days", duration(answer_time)),
            _tile("online", "Agents online", teams.online(org)),
            _tile(
                "csat",
                f"Satisfaction, 30 days ({rating['n']})",
                f"{rating['v']:.1f} / 5" if rating["n"] else "–",
            ),
        ],
        "charts": [
            {
                "key": "open_by_team",
                "title": "Open tickets by team",
                "x_label": "Team",
                "y_label": "Open tickets",
                "points": [{"x": t.name, "y": by_team.get(t.pk, 0)} for t in teams.teams(org)],
            }
        ],
        "lists": [
            {
                "key": "breached",
                "title": "Past their target",
                "empty": "No open ticket is late.",
                "items": _ticket_rows(
                    visible_tickets(user).filter(sla.breached(now)).order_by("resolution_due_at"), desk
                ),
            }
        ],
    }


def home_for(user) -> dict:
    now, desk = timezone.now(), sla.desk_for(user.org)
    everything = teams.sees_all_teams(user)
    out = overview(user, desk, now) if everything else {"tiles": [], "charts": [], "lists": []}
    tickets = visible_tickets(user)
    soon = tickets.filter(sla.breaching_soon(now)).order_by("resolution_due_at")
    chats = waiting_chats(user)
    if can(user, "tickets.update"):
        mine = (
            tickets.exclude(status__in=DONE)
            .filter(assignee=user)
            .order_by(F("resolution_due_at").asc(nulls_last=True))
        )
        out["tiles"].insert(0, _tile("mine", "My open tickets", mine.count(), "/tickets?view=mine"))
        out["lists"].insert(
            0,
            {
                "key": "mine",
                "title": "My open tickets",
                "empty": "Nothing is assigned to you.",
                "items": _ticket_rows(mine, desk),
            },
        )
    out["tiles"].append(_tile("breaching", "Breaching soon", soon.count(), "/tickets?view=breaching"))
    out["tiles"].append(
        _tile("chats", "New chats waiting", chats.count(), "/inbox?channel=chat&assignee=none")
    )
    out["lists"] += [
        {
            "key": "breaching",
            "title": "Breaching soon",
            "empty": "No deadline is close.",
            "items": _ticket_rows(soon, desk),
        },
        {
            "key": "chats",
            "title": "New chats waiting",
            "empty": "Nobody is waiting in the chat.",
            "items": [
                {
                    "id": str(c.pk),
                    "title": c.contact.name,
                    "text": c.preview,
                    "link": f"/inbox/{c.pk}",
                    "at": c.last_message_at.isoformat(),
                }
                for c in chats[:LIST]
            ],
        },
    ]
    # Someone who works here but is in no team sees nothing yet, and should know why.
    out["no_team"] = not everything and not teams.teams(user.org).filter(members__user=user).exists()
    return out
