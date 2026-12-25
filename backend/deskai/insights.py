"""Desk AI insights for supervisors and admins. Counts only: no model is asked anything here."""

import re
from collections import Counter
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from ai.models import AICall
from inbox.models import Conversation, MessageKind
from kb import search

from . import text
from .config import categories
from .models import Suggestion, SuggestionStatus, Triage

STOP_PHRASES = {"thank you", "my name", "can you", "could you"}


def _first_lines(org, since, until=None) -> list[tuple[str, str]]:
    rows = Conversation.objects.for_org(org).filter(created_at__gte=since, merged_into=None)
    if until:
        rows = rows.filter(created_at__lt=until)
    out = []
    for c in rows.select_related("contact").order_by("created_at")[:2000]:
        first = c.messages.filter(kind=MessageKind.INCOMING).order_by("created_at").first()
        line = f"{c.subject}. {first.body if first else ''}"
        # A customer's name is not an issue ("Call from Aditya" is not a spike), and it is personal data.
        for part in (c.contact.name if c.contact_id else "").split():
            if len(part) > 2:
                line = re.sub(rf"\b{re.escape(part)}\b", " ", line, flags=re.I)
        out.append((str(c.pk), line))
    return out


def _phrases(line: str) -> set[str]:
    """The 2- and 3-word phrases of a text's content words, for spotting the same problem twice."""
    words = search.words(line)
    grams = set()
    for n in (2, 3):
        for i in range(len(words) - n + 1):
            gram = words[i : i + n]
            ends = (gram[0], gram[-1])
            if any(w in search.STOP or len(w) < 3 or w.isdigit() for w in ends) or len(set(gram)) < n:
                continue
            if any(len(w) < 2 for w in gram):
                continue
            grams.add(" ".join(gram))
    return {g for g in grams if g not in STOP_PHRASES}


def emerging(org, now) -> list[dict]:
    """Phrases in at least 3 conversations of the last 24 hours, and at least three times as often as on an
    average day of the week before."""
    today = Counter(p for _, line in _first_lines(org, now - timedelta(hours=24)) for p in _phrases(line))
    before = Counter(
        p
        for _, line in _first_lines(org, now - timedelta(days=8), now - timedelta(hours=24))
        for p in _phrases(line)
    )
    out = []
    for phrase, n in today.most_common(40):
        average = before.get(phrase, 0) / 7
        times = n / max(average, 1)
        if n >= 3 and times >= 3:
            out.append({"phrase": phrase, "today": n, "average": round(average, 1), "times": round(times)})
    # One phrase per problem: "cooker lid" is part of the same spike as "pressure cooker".
    kept = []
    for row in sorted(out, key=lambda r: (-r["today"], -len(r["phrase"]))):
        words = set(row["phrase"].split())
        if not any(words & set(k["phrase"].split()) for k in kept):
            kept.append(row)
    return [{**r, "text": f"Spike: “{r['phrase']}” up {r['times']}x today"} for r in kept[:5]]


def reasons(org, now) -> list[dict]:
    """Top contact reasons of the last 7 days, each with the 7 days before, so a trend shows."""
    rows = Triage.objects.for_org(org).filter(conversation__created_at__gte=now - timedelta(days=14))
    label = {c["key"]: c["label"] for c in categories(org)}
    this_week, last_week = Counter(), Counter()
    for row in rows.select_related("conversation"):
        key = row.conversation.category or row.category or ""
        (this_week if row.conversation.created_at >= now - timedelta(days=7) else last_week)[key] += 1
    return [
        {
            "key": k or "none",
            "label": label.get(k, "Not categorised" if not k else k),
            "count": n,
            "previous": last_week[k],
        }
        for k, n in this_week.most_common(8)
    ]


def volume(org, now, days: int = 14) -> list[dict]:
    """New conversations per day (in the business's time zone), oldest first."""
    from zoneinfo import ZoneInfo

    from inbox.models import Conversation
    from teams.services import desk_settings

    zone = ZoneInfo(desk_settings(org).time_zone)
    today = now.astimezone(zone).date()
    counted = Counter(
        c.astimezone(zone).date()
        for c in Conversation.objects.for_org(org)
        .filter(created_at__gte=now - timedelta(days=days + 1), merged_into=None)
        .values_list("created_at", flat=True)
    )
    return [
        {"day": (today - timedelta(days=i)).isoformat(), "count": counted[today - timedelta(days=i)]}
        for i in range(days - 1, -1, -1)
    ]


def deflection(org, now) -> list[dict]:
    """Questions of the last 30 days that a public article answers, by article; and where none does."""
    answered, unanswered = Counter(), Counter()
    titles = {}
    label = {c["key"]: c["label"] for c in categories(org)}
    triage = {
        str(t.conversation_id): t.category
        for t in Triage.objects.for_org(org).filter(conversation__created_at__gte=now - timedelta(days=30))
    }
    for pk, line in _first_lines(org, now - timedelta(days=30))[:400]:
        hits = search.find(org, line, public_only=True, limit=1)
        if hits and hits[0].coverage >= 0.5:
            answered[str(hits[0].article.pk)] += 1
            titles[str(hits[0].article.pk)] = hits[0].article.title
        elif triage.get(pk):
            unanswered[triage[pk]] += 1
    out = [
        {
            "kind": "article",
            "article": k,
            "title": titles[k],
            "count": n,
            "text": f"{n} {'conversation' if n == 1 else 'conversations'} asked what “{titles[k]}” answers",
        }
        for k, n in answered.most_common(5)
    ]
    out += [
        {
            "kind": "gap",
            "category": k,
            "title": label.get(k, k),
            "count": n,
            "text": f"{n} {'conversation' if n == 1 else 'conversations'} about "
            f"{label.get(k, k).lower()} had no article that answers them",
        }
        for k, n in unanswered.most_common(3)
        if n >= 2
    ]
    return out


def acceptance(org, now) -> list[dict]:
    rows = (
        Suggestion.objects.for_org(org)
        .filter(created_at__gte=now - timedelta(days=30))
        .values("feature", "status")
        .annotate(n=Count("id"))
    )
    by: dict = {}
    for r in rows:
        entry = by.setdefault(r["feature"], {"feature": r["feature"], "shown": 0, "accepted": 0})
        entry["shown"] += r["n"]
        if r["status"] == SuggestionStatus.ACCEPTED:
            entry["accepted"] += r["n"]
    return [
        {**e, "percent": round(100 * e["accepted"] / e["shown"]) if e["shown"] else None}
        for e in sorted(by.values(), key=lambda e: e["feature"])
    ]


def cost(org, now, days: int = 14) -> list[dict]:
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = {
        r["day"]: r
        for r in AICall.objects.for_org(org)
        .filter(created_at__gte=start)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(calls=Count("id"), cost=Sum("cost"))
    }
    out = []
    for i in range(days):
        day = (start + timedelta(days=i)).date()
        r = rows.get(day, {})
        out.append(
            {
                "day": day.isoformat(),
                "calls": r.get("calls", 0),
                "cost": str(Decimal(r.get("cost") or 0).quantize(Decimal("0.01"))),
            }
        )
    return out


def overview(org) -> dict:
    from core.product import get_product

    now = timezone.now()
    return {
        "reasons": reasons(org, now),
        "volume": volume(org, now),
        "emerging": emerging(org, now),
        "deflection": deflection(org, now),
        "acceptance": acceptance(org, now),
        "cost": cost(org, now),
        "currency": get_product().get("currency", ""),
        "mood": dict(Counter(text.mood(m.body).label for m in _incoming_today(org, now))),
    }


def _incoming_today(org, now):
    from inbox.models import Message

    return Message.objects.for_org(org).filter(
        kind=MessageKind.INCOMING, created_at__gte=now - timedelta(hours=24)
    )[:500]
