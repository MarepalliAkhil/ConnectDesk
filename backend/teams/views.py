from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response

from core.views import PolicyAPIView
from demo.access import deny_demo

from . import services
from .models import Availability, Team, TeamMember


class TeamSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=60)
    auto_assign = serializers.BooleanField(required=False)
    members = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=200)


class AvailabilitySerializer(serializers.Serializer):
    away = serializers.BooleanField()


def team_list(org) -> list[dict]:
    away = set(Availability.objects.for_org(org).filter(away=True).values_list("user", flat=True))
    roles = dict(services.workers(org).values_list("user", "role"))
    people: dict = {}
    for m in TeamMember.objects.for_org(org).select_related("user").order_by("user__full_name"):
        if m.user_id in roles:
            person = {"id": str(m.user_id), "name": m.user.full_name, "away": m.user_id in away}
            people.setdefault(m.team_id, []).append(person)
    return [
        {"id": str(t.pk), "name": t.name, "auto_assign": t.auto_assign, "members": people.get(t.pk, [])}
        for t in services.teams(org)
    ]


class TeamListView(PolicyAPIView):
    """The teams, their people, and `helpers`: those who may be assigned a ticket of any team."""

    policy_actions = {"GET": "teams.read", "POST": "teams.manage"}

    def get(self, request):
        from core.policy import load_policy

        org = request.user.org
        everywhere = load_policy()["scopes"]["desk.all_teams"]["allowed"]
        people = services.workers(org).select_related("user").order_by("user__full_name")
        mine = TeamMember.objects.for_org(org).filter(user=request.user).values_list("team", flat=True)
        return Response(
            {
                "results": team_list(org),
                "mine": [str(pk) for pk in mine],
                "people": [
                    {"id": str(m.user_id), "name": m.user.full_name, "any_team": m.role in everywhere}
                    for m in people
                ],
            }
        )

    def post(self, request):
        deny_demo(request.user, "change teams")
        data = TeamSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.save_team(request.user, None, data.validated_data, request)
        return Response({"results": team_list(request.user.org)}, status=201)


class TeamView(PolicyAPIView):
    policy_action = "teams.manage"

    def patch(self, request, pk):
        team = Team.objects.for_org(request.user.org).filter(pk=pk).first()
        if team is None:
            raise Http404
        deny_demo(request.user, "change teams")
        data = TeamSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        services.save_team(request.user, team, data.validated_data, request)
        return Response({"results": team_list(request.user.org)})


class AvailabilityView(PolicyAPIView):
    """The page asks every minute while it is open, which is also how "online" is known."""

    policy_actions = {"GET": "desk.availability_read", "PUT": "desk.availability_update"}

    def get(self, request):
        services.seen(request.user)
        return Response({"away": services.is_away(request.user)})

    def put(self, request):
        data = AvailabilitySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.set_away(request.user, data.validated_data["away"], request)
        return Response(data.validated_data)
