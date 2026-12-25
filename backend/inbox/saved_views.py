"""Saved views of the inbox: a name for a set of filters. Private to their owner, unless a supervisor or
admin shares one with a team; then the team's members see it (and cannot change it)."""

from django.db.models import Q
from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response

from core.audit import audit
from core.views import PolicyAPIView
from teams import services as teams

from .models import SavedView

FILTERS = ("view", "channel", "status", "assignee", "team", "tag", "priority", "unread", "q")
MAX_VIEWS = 30


class ViewSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60)
    filters = serializers.DictField(child=serializers.CharField(max_length=100, allow_blank=True))
    pinned = serializers.BooleanField(required=False)

    def validate_filters(self, value):
        unknown = set(value) - set(FILTERS)
        if unknown:
            raise serializers.ValidationError(f"Unknown filter: {sorted(unknown)[0]}.")
        clean = {k: v.strip() for k, v in value.items() if v.strip()}
        if not clean:
            raise serializers.ValidationError("Choose at least one filter first.")
        return clean


def visible_views(user):
    mine = teams.teams(user.org).filter(members__user=user).values("pk")
    return (
        SavedView.objects.for_org(user.org)
        .filter(Q(owner=user) | Q(team__in=mine))
        .select_related("team", "owner")
    )


def view_dict(v: SavedView, user) -> dict:
    return {
        "id": str(v.pk),
        "name": v.name,
        "filters": v.filters,
        "pinned": v.pinned,
        "team": {"id": str(v.team_id), "name": v.team.name} if v.team else None,
        "owner": v.owner.full_name,
        "mine": v.owner_id == user.pk,
    }


def own_view(request, pk) -> SavedView:
    row = SavedView.objects.for_org(request.user.org).filter(pk=pk, owner=request.user).first()
    if row is None:
        raise Http404
    return row


class SavedViewListView(PolicyAPIView):
    policy_action = "inbox.views"

    def get(self, request):
        return Response(
            {"results": [view_dict(v, request.user) for v in visible_views(request.user).distinct()]}
        )

    def post(self, request):
        data = ViewSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        rows = SavedView.objects.for_org(request.user.org)
        if rows.filter(owner=request.user).count() >= MAX_VIEWS:
            return Response({"detail": f"Keep at most {MAX_VIEWS} views."}, status=400)
        if rows.filter(owner=request.user, name__iexact=data.validated_data["name"]).exists():
            return Response({"name": ["You already have a view with this name."]}, status=400)
        row = rows.create(owner=request.user, **data.validated_data)
        audit(request, "inbox.view_saved", target=row)
        return Response(view_dict(row, request.user), status=201)


class SavedViewView(PolicyAPIView):
    policy_action = "inbox.views"

    def patch(self, request, pk):
        row = own_view(request, pk)
        data = ViewSerializer(data={"name": row.name, "filters": row.filters, **request.data}, partial=False)
        data.is_valid(raise_exception=True)
        name = data.validated_data["name"]
        mine = SavedView.objects.for_org(request.user.org).filter(owner=request.user).exclude(pk=row.pk)
        if mine.filter(name__iexact=name).exists():
            return Response({"name": ["You already have a view with this name."]}, status=400)
        changed = sorted(k for k, v in data.validated_data.items() if getattr(row, k) != v)
        for k, v in data.validated_data.items():
            setattr(row, k, v)
        row.save()
        if changed:
            audit(request, "inbox.view_changed", target=row, changed=changed)
        return Response(view_dict(row, request.user))

    def delete(self, request, pk):
        row = own_view(request, pk)
        row.delete()
        audit(request, "inbox.view_deleted", name=row.name)
        return Response(status=204)


class SavedViewShareView(PolicyAPIView):
    """POST {"team": id or null}: share one's own view with a team, or stop sharing it."""

    policy_action = "inbox.views_share"

    def post(self, request, pk):
        row = own_view(request, pk)
        team_id = request.data.get("team")
        if team_id:
            team_id = serializers.UUIDField().run_validation(str(team_id))
        row.team = teams.get_team(request.user.org, team_id) if team_id else None
        row.save(update_fields=["team"])
        audit(request, "inbox.view_shared", target=row, team=str(row.team_id) if row.team_id else None)
        return Response(view_dict(row, request.user))
