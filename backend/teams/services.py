"""Teams, who works in them, who is available, and whose turn it is."""

from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.audit import audit
from core.policy import allowed_principals, in_scope

from .models import Availability, DeskSettings, Team, TeamMember

DEFAULT_TEAMS = ("Support", "Billing", "Sales")
ONLINE = timedelta(minutes=5)


def desk_settings(org) -> DeskSettings:
    """The organisation's settings. The first call sets up the default teams too."""
    row = DeskSettings.objects.for_org(org).select_related("default_team").first()
    if row is not None:
        return row
    with transaction.atomic():
        row, created = DeskSettings.objects.for_org(org).get_or_create(org=org)
        if created:
            for name in DEFAULT_TEAMS:
                team, _ = Team.objects.for_org(org).get_or_create(name=name)
                row.default_team = row.default_team or team
            row.save(update_fields=["default_team"])
    return row


def teams(org):
    desk_settings(org)
    return Team.objects.for_org(org)


def get_team(org, team_id) -> Team:
    team = teams(org).filter(pk=team_id).first()
    if team is None:
        raise ValidationError({"team": "Choose one of your teams."})
    return team


# ---------------------------------------------------------------- who sees and who works
def sees_all_teams(user) -> bool:
    return in_scope(user, "desk.all_teams")


def only_visible(user, rows, prefix: str = ""):
    """Limit tickets or conversations to what this person may see: their teams' and their own, unless the
    policy gives their role every team (scope desk.all_teams). `prefix`: the way from the row to them."""
    if sees_all_teams(user):
        return rows
    mine = TeamMember.objects.for_org(user.org).filter(user=user).values("team")
    return rows.filter(Q(**{f"{prefix}team__in": mine}) | Q(**{f"{prefix}assignee": user}))


def workers(org):
    """Active memberships whose role may work on tickets."""
    from orgs.models import Membership

    roles = allowed_principals("tickets.update")
    return Membership.objects.filter(org=org, is_active=True, user__is_active=True, role__in=roles)


def may_be_assigned(team: Team, user) -> bool:
    """Someone in the team, or a person who sees every team (a supervisor steps in anywhere)."""
    membership = workers(team.org).filter(user=user).first()
    if membership is None:
        return False
    if TeamMember.objects.for_org(team.org).filter(team=team, user=user).exists():
        return True
    from core.policy import load_policy

    return membership.role in load_policy()["scopes"]["desk.all_teams"]["allowed"]


def get_assignee(team: Team, user_id):
    from accounts.models import User

    user = User.objects.filter(pk=user_id).first()
    if user is None or not may_be_assigned(team, user):
        raise ValidationError({"assignee": f"Choose someone in the {team.name} team."})
    return user


# ---------------------------------------------------------------- availability
def _away(org):
    return Availability.objects.for_org(org).filter(away=True).values("user")


def is_away(user) -> bool:
    return Availability.objects.for_org(user.org).filter(user=user, away=True).exists()


def set_away(user, away: bool, request=None) -> None:
    Availability.objects.for_org(user.org).update_or_create(user=user, defaults={"away": away})
    audit(request, "teams.away" if away else "teams.available", actor=user)


def seen(user) -> None:
    """Remember that the person's page is open (at most one write a minute)."""
    if cache.add(f"seen:{user.org.pk}:{user.pk}", 1, 60):
        Availability.objects.for_org(user.org).update_or_create(
            user=user, defaults={"last_seen_at": timezone.now()}
        )


def online(org) -> int:
    """People who may work on tickets, are not away, and had the app open in the last five minutes."""
    rows = Availability.objects.for_org(org).filter(away=False, last_seen_at__gte=timezone.now() - ONLINE)
    return rows.filter(user__in=workers(org).values("user")).count()


def available_members(team: Team):
    rows = TeamMember.objects.for_org(team.org).filter(team=team, user__in=workers(team.org).values("user"))
    return rows.exclude(user__in=_away(team.org)).select_related("user")


def next_in_turn(team: Team, now=None):
    """Round robin: the available person of the team who has waited longest, or None. Call it inside a
    transaction: the team is locked, so two tickets at the same moment go to two people."""
    Team.objects.for_org(team.org).select_for_update().get(pk=team.pk)
    turn = available_members(team).order_by(F("last_assigned_at").asc(nulls_first=True), "user__full_name")
    member = turn.first()
    if member is None:
        return None
    member.last_assigned_at = now or timezone.now()
    member.save(update_fields=["last_assigned_at"])
    return member.user


# ---------------------------------------------------------------- admin
@transaction.atomic
def save_team(user, team: Team | None, changes: dict, request=None) -> Team:
    org = user.org
    rows = teams(org)
    name = changes.get("name", team.name if team else "").strip()
    if rows.filter(name__iexact=name).exclude(pk=team.pk if team else None).exists():
        raise ValidationError({"name": "You already have a team with this name."})
    created = team is None
    team = team or Team(org=org)
    team.name = name
    team.auto_assign = changes.get("auto_assign", team.auto_assign)
    team.save()
    if "members" in changes:
        wanted = set(changes["members"])
        people = set(workers(org).filter(user__in=wanted).values_list("user", flat=True))
        if wanted - people:
            raise ValidationError({"members": "Choose people of your organisation who work on tickets."})
        members = TeamMember.objects.for_org(org).filter(team=team)
        members.exclude(user__in=people).delete()
        for person in people - set(members.values_list("user", flat=True)):
            members.create(team=team, user_id=person)
    audit(
        request,
        "teams.created" if created else "teams.updated",
        actor=user,
        target=team,
        fields=sorted(changes),
    )
    return team
