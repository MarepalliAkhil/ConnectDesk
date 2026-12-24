from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core.audit import audit
from core.policy import can
from core.product import at_least, get_product, role_keys, role_label
from core.utils import paginate
from core.views import PolicyAPIView
from demo.access import deny_demo

from . import services
from .models import Invite, Membership


class PostOnlyInviteThrottle(ScopedRateThrottle):
    scope = "invite"

    def allow_request(self, request, view):
        view.throttle_scope = self.scope
        return request.method != "POST" or super().allow_request(request, view)


class RoleField(serializers.CharField):
    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if value not in role_keys():
            raise serializers.ValidationError("Choose one of the roles.")
        return value


class OrgSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=120)


class MemberSerializer(serializers.Serializer):
    role = RoleField(max_length=20, required=False)
    is_active = serializers.BooleanField(required=False)


class InviteSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    role = RoleField(max_length=20, required=False)


def org_dict(membership: Membership, current) -> dict:
    return {
        "id": str(membership.org_id),
        "name": membership.org.name,
        "role": membership.role,
        "role_label": membership.role_label,
        "is_demo": membership.org.is_demo,
        "current": membership.org_id == current.pk,
    }


class OrgView(PolicyAPIView):
    """GET: the organisations I belong to. PATCH: rename the one I am working in."""

    policy_actions = {"GET": "org.read", "PATCH": "org.update"}

    def get(self, request):
        rows = Membership.objects.filter(user=request.user, is_active=True).select_related("org")
        return Response({"results": [org_dict(m, request.user.org) for m in rows]})

    def patch(self, request):
        deny_demo(request.user, "change the organisation")
        data = OrgSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        org = request.user.org
        org.name = data.validated_data["name"].strip()
        org.save(update_fields=["name"])
        audit(request, "org.update", target=org, org=org, fields=["name"])
        return Response(org_dict(request.user.membership, org))


class OrgSwitchView(PolicyAPIView):
    policy_action = "org.switch"
    check_org_header = False

    def post(self, request):
        data = serializers.UUIDField().run_validation(request.data.get("org") or None)
        services.switch(request, data)
        return Response(org_dict(request.user.membership, request.user.org))


def member_dict(m: Membership, viewer) -> dict:
    return {
        "id": str(m.id),
        "user_id": str(m.user_id),
        "full_name": m.user.full_name,
        "email": m.user.email,
        "role": m.role,
        "role_label": m.role_label,
        "is_active": m.is_active,
        "joined_at": m.created_at.isoformat(),
        # What the page may offer; the server checks it again.
        "can_edit": (
            m.user_id != viewer.pk and can(viewer, "members.update") and at_least(viewer.role, m.role)
        ),
    }


class MemberListView(PolicyAPIView):
    policy_action = "members.list"

    def get(self, request):
        qs = Membership.objects.filter(org=request.user.org).select_related("user", "org")
        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(user__full_name__icontains=q) | Q(user__email__icontains=q))
        return paginate(self, request, qs, lambda m: member_dict(m, request.user))


class MemberView(PolicyAPIView):
    policy_action = "members.update"

    def patch(self, request, pk):
        deny_demo(request.user, "change people")
        data = MemberSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        membership = services.update_member(request, pk, **data.validated_data)
        if membership is None:
            raise Http404
        return Response(member_dict(membership, request.user))


def invite_dict(row: Invite) -> dict:
    return {
        "id": str(row.id),
        "email": row.email,
        "role": row.role,
        "role_label": role_label(row.role),
        "invited_by": row.invited_by.full_name if row.invited_by else None,
        "expires_at": row.expires_at.isoformat(),
        "expired": row.expires_at <= timezone.now(),
    }


class InviteListView(PolicyAPIView):
    policy_action = "invites.manage"
    throttle_classes = [PostOnlyInviteThrottle]

    def get(self, request):
        rows = Invite.objects.filter(org=request.user.org, accepted_at=None).select_related("invited_by")
        return paginate(self, request, rows, invite_dict)

    def post(self, request):
        """Invite someone; the same address again sends a new link."""
        deny_demo(request.user, "invite people")
        data = InviteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        role = data.validated_data.get("role") or get_product()["defaultInviteRole"]
        return Response(invite_dict(services.invite(request, data.validated_data["email"], role)), status=201)


class InviteView(PolicyAPIView):
    policy_action = "invites.manage"

    def delete(self, request, pk):
        deny_demo(request.user, "cancel invites")
        if not services.cancel_invite(request, pk):
            raise Http404
        return Response(status=204)
