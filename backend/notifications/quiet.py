"""Quiet hours and the Morning summary.

Each person's settings live on their notification preferences (Profile.notification_prefs):

- quiet_enabled (off until the person turns it on), quiet_start, quiet_end, time_zone. During quiet hours
  a non-essential notification is held (it appears when they end, or on "Show now") and so is its email.
- digest_time: once a day, if anything was held, one "Morning summary" says how many of each category.
- Account messages and ESSENTIAL_KINDS (notifications.services) are never held.
- QUIET_HOURS_ENABLED=false turns holding off everywhere.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from django.conf import settings
from django.utils import timezone

DEFAULTS = {
    "quiet_enabled": False,
    "quiet_start": "21:00",
    "quiet_end": "08:00",
    "digest_time": "08:30",
    "time_zone": "Asia/Kolkata",
}
HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def is_valid_zone(name: str) -> bool:
    if not name or name not in _zones():
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


_ZONES: set[str] | None = None


def _zones() -> set[str]:
    global _ZONES
    if _ZONES is None:
        _ZONES = available_timezones()
    return _ZONES


def settings_for(user) -> dict:
    """The person's quiet-hours settings with defaults filled in."""
    from accounts.models import Profile

    prefs = Profile.objects.filter(user_id=user.pk).values_list("notification_prefs", flat=True).first() or {}
    return from_prefs(prefs)


def from_prefs(prefs: dict) -> dict:
    out = dict(DEFAULTS)
    for key in ("quiet_start", "quiet_end", "digest_time"):
        if isinstance(prefs.get(key), str) and HHMM.match(prefs[key]):
            out[key] = prefs[key]
    if isinstance(prefs.get("quiet_enabled"), bool):
        out["quiet_enabled"] = prefs["quiet_enabled"]
    if isinstance(prefs.get("time_zone"), str) and is_valid_zone(prefs["time_zone"]):
        out["time_zone"] = prefs["time_zone"]
    return out


def validate(data) -> dict:
    """The quiet-hours fields of a request, checked (raises a 400 with the field's problem)."""
    from rest_framework.exceptions import ValidationError

    if not isinstance(data, dict):
        raise ValidationError({"detail": "Send the settings as an object."})
    out: dict = {}
    if "quiet_enabled" in data:
        if not isinstance(data["quiet_enabled"], bool):
            raise ValidationError({"quiet_enabled": "Send true or false."})
        out["quiet_enabled"] = data["quiet_enabled"]
    for key in ("quiet_start", "quiet_end", "digest_time"):
        if key in data:
            if not isinstance(data[key], str) or not HHMM.match(data[key]):
                raise ValidationError({key: "Use a 24-hour time such as 21:00."})
            out[key] = data[key]
    if "time_zone" in data:
        if not isinstance(data["time_zone"], str) or not is_valid_zone(data["time_zone"]):
            raise ValidationError({"time_zone": "Choose a time zone such as Asia/Kolkata."})
        out["time_zone"] = data["time_zone"]
    return out


def _clock(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def in_quiet_hours(conf: dict, now: datetime) -> bool:
    if not conf["quiet_enabled"]:
        return False
    start, end = _clock(conf["quiet_start"]), _clock(conf["quiet_end"])
    if start == end:
        return False
    local = now.astimezone(ZoneInfo(conf["time_zone"])).time()
    if start < end:
        return start <= local < end
    return local >= start or local < end  # across midnight (21:00 to 08:00)


def quiet_ends_at(conf: dict, now: datetime) -> datetime:
    """The next time quiet hours end (as an aware UTC time)."""
    zone = ZoneInfo(conf["time_zone"])
    local = now.astimezone(zone)
    end = _clock(conf["quiet_end"])
    candidate = datetime.combine(local.date(), end, tzinfo=zone)
    if candidate <= local:
        candidate = datetime.combine(local.date() + timedelta(days=1), end, tzinfo=zone)
    return candidate.astimezone(UTC)


def is_essential(kind: str) -> bool:
    from .services import ESSENTIAL_KINDS
    from .templates import category_for

    return kind in ESSENTIAL_KINDS or category_for(kind) == "account"


def hold_until(user, kind: str, now: datetime | None = None, conf: dict | None = None) -> datetime | None:
    """When a notification or email for this person may appear, or None to deliver it now."""
    if not settings.QUIET_HOURS_ENABLED or is_essential(kind):
        return None
    now = now or timezone.now()
    conf = conf or settings_for(user)
    if not in_quiet_hours(conf, now):
        return None
    return quiet_ends_at(conf, now)


# ---------------------------------------------------------------- Morning summary
def summary_text(counts: dict[str, int]) -> str:
    from .templates import CATEGORIES

    return ", ".join(f"{label}: {counts[key]}" for key, label in CATEGORIES.items() if counts.get(key))


def digest_due(conf: dict, now: datetime) -> bool:
    zone = ZoneInfo(conf["time_zone"])
    local = now.astimezone(zone)
    return local.time() >= _clock(conf["digest_time"])


def send_digests(now: datetime | None = None, limit: int = 200) -> int:
    """Tick: one Morning summary per person whose held items are released and whose digest time has
    passed today. Each held item is counted once (digest_at)."""
    from accounts.models import User

    from .models import Notification
    from .services import bell
    from .templates import category_for

    now = now or timezone.now()
    pending = (
        Notification.objects.filter(held_until__isnull=False, digest_at__isnull=True, held_until__lte=now)
        .values_list("user_id", flat=True)
        .distinct()
    )
    sent = 0
    for user in User.objects.filter(pk__in=list(pending[:limit]), is_active=True):
        conf = settings_for(user)
        if not digest_due(conf, now):
            continue
        rows = list(
            Notification.objects.filter(
                user=user, held_until__isnull=False, digest_at__isnull=True, held_until__lte=now
            ).values_list("pk", "kind")
        )
        if not rows:
            continue
        counts: dict[str, int] = {}
        for _, kind in rows:
            category = category_for(kind)
            counts[category] = counts.get(category, 0) + 1
        Notification.objects.filter(pk__in=[pk for pk, _ in rows]).update(digest_at=now)
        bell(
            user,
            org=None,
            kind="morning_summary",
            title="Morning summary",
            body=f"While you were away: {summary_text(counts)}.",
            link="/notifications",
        )
        sent += 1
    return sent
