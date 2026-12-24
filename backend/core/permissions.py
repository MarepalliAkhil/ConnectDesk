import hmac

from django.conf import settings
from rest_framework.permissions import BasePermission

from .policy import ANONYMOUS, INTERNAL, PLATFORM, allowed_principals


def resolve_action(view, method: str) -> str | None:
    """Policy action for this view and HTTP method; None means deny."""
    actions = getattr(view, "policy_actions", None)
    if actions:
        if method in ("HEAD", "OPTIONS"):
            method = "GET"
        return actions.get(method)
    return getattr(view, "policy_action", None)


def internal_secret_ok(request) -> bool:
    supplied = request.headers.get("X-Tick-Secret", "")
    expected = settings.INTERNAL_TICK_SECRET
    return bool(supplied) and hmac.compare_digest(supplied.encode(), expected.encode())


class PolicyPermission(BasePermission):
    """Deny by default; allow only what shared/policy.json grants to the person's role in the
    organisation they are working in."""

    message = "Your role is not allowed to perform this action."

    def has_permission(self, request, view) -> bool:
        allowed = allowed_principals(resolve_action(view, request.method))
        if not allowed:
            return False
        if INTERNAL in allowed:
            return internal_secret_ok(request)
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return ANONYMOUS in allowed
        if PLATFORM in allowed:
            return bool(user.role) and user.is_platform_admin
        return bool(user.role) and user.role in allowed
