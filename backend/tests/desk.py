"""Helpers for the ConnectDesk tests: a desk with teams and people in them, and a clock that can be set."""

from datetime import UTC, datetime

from django.utils import timezone

from contacts.services import contact_for
from inbox import services as inbox
from teams.models import Team, TeamMember
from teams.services import teams
from tickets import services as tickets

MONDAY = datetime(2026, 11, 30, 4, 30, tzinfo=UTC)  # Monday 30 November 2026, 10:00 in India


class Clock:
    """Stands in for timezone.now(): tests move it by hand."""

    def __init__(self, now=MONDAY):
        self.now = now

    def __call__(self):
        return self.now


def team(org, name: str = "Support") -> Team:
    return teams(org).get(name=name)


def put_in(team_: Team, *users) -> None:
    for user in users:
        TeamMember.objects.for_org(team_.org).create(team=team_, user=user)


def email_from(org, address="mina@mailbox.in", name="Mina Das", subject="Broken lamp", body="It broke."):
    return inbox.receive_email(org, from_email=address, from_name=name, subject=subject, body=body)[0]


def ticket_for(org, address="mina@mailbox.in", *, team_name="Support", **values):
    conversation = inbox.start_conversation(
        org,
        contact_for(org, email=address, name="Mina Das"),
        channel="email",
        subject="Broken lamp",
        team=team(org, team_name),
    )
    return tickets.open_ticket(None, conversation, values)


def freeze(monkeypatch, now=MONDAY) -> Clock:
    clock = Clock(now)
    monkeypatch.setattr(timezone, "now", clock)
    return clock


def ist_after(*, hours: float):
    """So many hours after the start of the frozen Monday, still inside opening hours if below eight."""
    from datetime import timedelta

    return MONDAY + timedelta(hours=hours)
