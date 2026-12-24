from rest_framework.throttling import BaseThrottle

from .models import AuditLog

_FROM_CONTEXT = object()


def client_ip(request) -> str | None:
    if request is None:
        return None
    return BaseThrottle().get_ident(request) or None


def audit(request, action: str, *, actor=None, target=None, org=_FROM_CONTEXT, **meta) -> AuditLog:
    """Record a sensitive action. Never put personal data in meta.

    The row belongs to `org`; by default that is the target's organisation, else the actor's current one.
    """
    if actor is None and request is not None:
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            actor = user
    if org is _FROM_CONTEXT:
        org = getattr(target, "org", None) if hasattr(target, "org_id") else None
        org = org or getattr(actor, "org", None)
    target_type = target_id = ""
    if target is not None:
        target_type = target._meta.model_name
        target_id = str(target.pk)
    return AuditLog.objects.create(
        org=org,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        ip_address=client_ip(request),
        meta=meta,
    )
