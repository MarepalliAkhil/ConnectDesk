"""Business time: how long the desk was open between two moments, and when so many open seconds are over.

Everything is worked out in UTC from the desk's own opening times, so a daylight-saving change makes a day
longer or shorter exactly as it does for the people working it. No database here: `calendar_for(org)` loads
the settings once, and the rest is arithmetic (docs/SLA.md has examples)."""

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

CLOCK = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$|^24:00$")
LOOK_AHEAD_DAYS = 3660  # a safety net: with at least one open weekday a target is reached long before


def _moment(day: date, clock: str, zone: ZoneInfo) -> datetime:
    if clock == "24:00":
        day, clock = day + timedelta(days=1), "00:00"
    hour, minute = clock.split(":")
    return datetime.combine(day, time(int(hour), int(minute)), tzinfo=zone).astimezone(UTC)


@dataclass(frozen=True)
class Calendar:
    zone: ZoneInfo
    hours: dict  # {"0": ["09:00", "18:00"], ...}: Monday is 0, a missing day is closed
    holidays: frozenset = field(default_factory=frozenset)

    def window(self, day: date) -> tuple[datetime, datetime] | None:
        """When the desk opens and closes on this local date, or None if it is closed all day."""
        clocks = self.hours.get(str(day.weekday()))
        if not clocks or day in self.holidays:
            return None
        return _moment(day, clocks[0], self.zone), _moment(day, clocks[1], self.zone)

    def local_date(self, moment: datetime) -> date:
        return moment.astimezone(self.zone).date()

    def is_open(self, moment: datetime) -> bool:
        window = self.window(self.local_date(moment))
        return window is not None and window[0] <= moment < window[1]

    def seconds_between(self, start: datetime, end: datetime) -> int:
        total, day, last = 0.0, self.local_date(start), self.local_date(end)
        while day <= last:
            window = self.window(day)
            if window:
                overlap = (min(window[1], end) - max(window[0], start)).total_seconds()
                total += max(0.0, overlap)
            day += timedelta(days=1)
        return int(total)

    def after(self, start: datetime, seconds: float) -> datetime:
        """The moment when the desk has been open for `seconds` since `start`."""
        start, left, day = start.astimezone(UTC), float(seconds), self.local_date(start)
        if left <= 0:
            return start
        for _ in range(LOOK_AHEAD_DAYS):
            window = self.window(day)
            if window:
                begin = max(window[0], start)
                open_for = (window[1] - begin).total_seconds()
                if open_for >= left:
                    return begin + timedelta(seconds=left)
                left -= max(0.0, open_for)
            day += timedelta(days=1)
        return start + timedelta(days=LOOK_AHEAD_DAYS)

    def before(self, end: datetime, seconds: float) -> datetime:
        """The moment from which the desk has been open for `seconds` until `end` (demo data)."""
        end, left, day = end.astimezone(UTC), float(seconds), self.local_date(end)
        for _ in range(LOOK_AHEAD_DAYS):
            window = self.window(day)
            if window:
                finish = min(window[1], end)
                open_for = (finish - window[0]).total_seconds()
                if open_for >= left:
                    return finish - timedelta(seconds=left)
                left -= max(0.0, open_for)
            day -= timedelta(days=1)
        return end


def check_hours(hours) -> dict:
    """Validated opening times, or ValueError with a sentence to show."""
    if not isinstance(hours, dict) or set(hours) - {str(d) for d in range(7)}:
        raise ValueError("Give opening times per weekday, 0 (Monday) to 6 (Sunday).")
    out = {}
    for day, clocks in hours.items():
        if not clocks:
            continue
        valid = isinstance(clocks, list) and len(clocks) == 2
        if not valid or not all(isinstance(c, str) and CLOCK.match(c) for c in clocks):
            raise ValueError("Write times as HH:MM, for example 09:00.")
        if clocks[0] >= clocks[1]:
            raise ValueError("Closing time must be after opening time.")
        out[day] = list(clocks)
    if not out:
        raise ValueError("Open on at least one day a week.")
    return out


def calendar_for(org) -> Calendar:
    from .models import Holiday
    from .services import desk_settings

    row = desk_settings(org)
    dates = Holiday.objects.for_org(org).values_list("date", flat=True)
    return Calendar(ZoneInfo(row.time_zone), row.hours, frozenset(dates))
