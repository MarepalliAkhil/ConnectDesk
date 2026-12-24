"""Tiles and charts for the dashboard (picked up by core.views.DashboardView)."""

from datetime import timedelta

from django.db.models import Count
from django.db.models.functions import TruncWeek
from django.utils import timezone

from core.policy import can

from .services import visible_notes


def widgets(user) -> dict:
    if not can(user, "notes.read"):
        return {}
    notes = visible_notes(user)
    this_week = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    this_week -= timedelta(days=this_week.weekday())
    first = this_week - timedelta(weeks=7)
    counts = dict(
        notes.filter(created_at__gte=first)
        .annotate(week=TruncWeek("created_at"))
        .order_by()
        .values_list("week")
        .annotate(n=Count("pk"))
    )
    weeks = [first + timedelta(weeks=i) for i in range(8)]
    return {
        "tiles": [
            {"key": "notes", "label": "Notes", "value": notes.count(), "link": "/notes"},
            {"key": "my_notes", "label": "Written by me", "value": notes.filter(author=user).count()},
        ],
        "charts": [
            {
                "key": "notes_per_week",
                "title": "Notes written per week",
                "x_label": "Week starting",
                "y_label": "Notes",
                "points": [{"x": f"{w.day} {w:%b}", "y": counts.get(w, 0)} for w in weeks],
            }
        ],
    }
