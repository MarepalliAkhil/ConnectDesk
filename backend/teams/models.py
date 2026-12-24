import secrets

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from orgs.scoping import OrgModel


def new_public_key() -> str:
    return secrets.token_hex(6)


def default_hours() -> dict:
    """Monday (0) to Friday (4), 9 to 6. A day that is not listed is closed."""
    return {str(day): ["09:00", "18:00"] for day in range(5)}


class DeskSettings(OrgModel):
    """One row per organisation: its opening hours, and how its public pages find it."""

    # Names the business in the address of the public form and the chat widget. Not a secret.
    public_key = models.CharField(max_length=24, unique=True, default=new_public_key)
    time_zone = models.CharField(max_length=64, default="Asia/Kolkata")
    hours = models.JSONField(default=default_hours)
    greeting = models.CharField(max_length=200, default="Hello! How can we help you today?")
    # Where messages go when nobody chose a team.
    default_team = models.ForeignKey(
        "Team", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    next_ticket = models.PositiveIntegerField(default=1)

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org"], name="uniq_desk_settings")]


class Holiday(OrgModel):
    date = models.DateField()
    name = models.CharField(max_length=80)

    class Meta(OrgModel.Meta):
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["org", "date"], name="uniq_holiday")]


class Team(OrgModel):
    name = models.CharField(max_length=60)
    # On: a new ticket goes to the next available person (round robin). Off: someone assigns it by hand.
    auto_assign = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(OrgModel.Meta):
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint("org", Lower("name"), name="uniq_team_name")]

    def __str__(self) -> str:
        return self.name


class TeamMember(OrgModel):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    # Round robin gives the next ticket to whoever waited longest.
    last_assigned_at = models.DateTimeField(null=True, blank=True)

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["team", "user"], name="uniq_team_member")]


class Availability(OrgModel):
    """Away or not, and when the person's page last called. No row means available and never seen."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    away = models.BooleanField(default=False)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org", "user"], name="uniq_availability")]
