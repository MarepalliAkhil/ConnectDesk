"""May this lead be called now? One function, asked before every sales call, whichever button started it."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from calls.engine import is_do_not_call
from teams.calendar import _moment

from .models import FINISHED, Campaign, Lead

DEFAULT_WINDOW = ("09:00", "21:00")


@dataclass(frozen=True)
class Refusal:
    reason: str
    # When it is worth trying again; None: never, as things are now.
    again_at: datetime | None = None


def window_opens(lead: Lead, window: tuple[str, str], now: datetime) -> datetime | None:
    """None while calling is allowed; otherwise the moment it is allowed again, in the lead's time zone."""
    zone = ZoneInfo(lead.time_zone)
    today = now.astimezone(zone).date()
    if _moment(today, window[0], zone) <= now < _moment(today, window[1], zone):
        return None
    opens = _moment(today, window[0], zone)
    return opens if now < opens else _moment(today + timedelta(days=1), window[0], zone)


def refusal(lead: Lead, campaign: Campaign | None, now: datetime) -> Refusal | None:
    if not lead.phone:
        return Refusal("No phone number")
    if is_do_not_call(lead.org, lead.phone):
        return Refusal("On the do-not-call list")
    if not lead.consent_source:
        return Refusal("No consent recorded")
    if lead.stage in FINISHED:
        return Refusal(f"Already {lead.get_stage_display().lower()}")
    window = (campaign.window_start, campaign.window_end) if campaign else DEFAULT_WINDOW
    opens = window_opens(lead, window, now)
    if opens:
        local = now.astimezone(ZoneInfo(lead.time_zone))
        return Refusal(
            f"Outside calling hours: it is {local:%H:%M} there, allowed {window[0]} to {window[1]}", opens
        )
    return None
