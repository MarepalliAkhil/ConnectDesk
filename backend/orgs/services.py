"""Organisations, people and invites. Every rule about who may change whom lives here."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from core.audit import audit
from core.product import at_least, get_product, role_keys, role_label, top_role
from demo.access import is_demo_email

from .models import Invite, Membership, Organisation


def active_membership(user) -> Membership | None:
    """The person's current organisation and role: the one they chose last if it still works, else their
    first active one. None when they belong nowhere."""
    rows = Membership.objects.select_related("org").filter(user=user, is_active=True)
    if user.active_org_id:
        current = rows.filter(org_id=user.active_org_id).first()
        if current is not None:
            return current
    return rows.first()


@transaction.atomic
def create_organisation(name: str, owner, *, is_demo: bool = False) -> Organisation:
    org = Organisation.objects.create(name=name.strip(), is_demo=is_demo)
    join(org, owner, top_role())
    return org


def join(org: Organisation, user, role: str) -> Membership:
    """Add the person (or restore them) with this role, and make it the organisation they work in."""
    if role not in role_keys():
        raise ValidationError({"role": "Choose one of the roles."})
    membership, _ = Membership.objects.update_or_create(
        org=org, user=user, defaults={"role": role, "is_active": True}
    )
    user.active_org = org
    user.save(update_fields=["active_org"])
    user.forget_membership()
    return membership


def switch(request, org_id) -> None:
    user = request.user
    membership = Membership.objects.filter(user=user, org_id=org_id, is_active=True).first()
    if membership is None:
        raise ValidationError({"org": "You do not belong to that organisation."})
    user.active_org_id = membership.org_id
    user.save(update_fields=["active_org"])
    user.forget_membership()


def check_role(actor_role: str, role: str) -> None:
    """Nobody may hand out, or touch, a role above their own."""
    if role not in role_keys():
        raise ValidationError({"role": "Choose one of the roles."})
    if not at_least(actor_role, role):
        raise PermissionDenied(f"Only {role_label(role)} can do that.")


@transaction.atomic
def update_member(request, membership_id, *, role: str | None = None, is_active: bool | None = None):
    actor = request.user
    # Lock the organisation's people, so two owners cannot demote each other at the same moment.
    people = {m.pk: m for m in Membership.objects.select_for_update().filter(org=actor.org)}
    target = people.get(membership_id)
    if target is None:
        return None
    if target.user_id == actor.pk:
        raise ValidationError({"detail": "You cannot change your own role or remove yourself."})
    check_role(actor.role, target.role)
    changed = {}
    if role is not None and role != target.role:
        check_role(actor.role, role)
        changed["role"] = [target.role, role]
        target.role = role
    if is_active is not None and is_active != target.is_active:
        changed["is_active"] = is_active
        target.is_active = is_active
    if not changed:
        return target
    top = top_role()
    if not any(m.role == top and m.is_active for m in people.values()):
        raise ValidationError({"detail": f"An organisation needs at least one {role_label(top)}."})
    target.save(update_fields=["role", "is_active"])
    audit(request, "members.update", target=target, **changed)
    if "role" in changed and target.is_active:
        from notifications.services import notify

        notify(
            target.user,
            org=target.org,
            kind="role_changed",
            title=f"You are now {role_label(target.role)} in {target.org.name}",
            body=f"{actor.full_name} changed your role from {role_label(changed['role'][0])}.",
            link=get_product()["home"],
        )
    return target


# ---------------------------------------------------------------- invites
def _digest(raw: str) -> str:
    return hashlib.sha256((raw or "").encode()).hexdigest()


@transaction.atomic
def invite(request, email: str, role: str) -> Invite:
    """Invite an address, or send its open invite again with a new link (the old link stops working)."""
    actor, org = request.user, request.user.org
    email = email.strip().lower()
    check_role(actor.role, role)
    if is_demo_email(email):
        raise ValidationError({"email": "Demo accounts cannot be invited."})
    if Membership.objects.filter(org=org, user__email=email, is_active=True).exists():
        raise ValidationError({"email": "This person is already in your organisation."})
    existing = Invite.objects.select_for_update().filter(org=org, email=email, accepted_at=None).first()
    if existing is not None:
        check_role(actor.role, existing.role)
    raw = secrets.token_urlsafe(32)
    row, created = Invite.objects.update_or_create(
        org=org,
        email=email,
        accepted_at=None,
        defaults={
            "role": role,
            "token_hash": _digest(raw),
            "invited_by": actor,
            "expires_at": timezone.now() + timedelta(days=settings.INVITE_DAYS),
        },
    )
    from notifications.services import queue_email

    product = get_product()["name"]
    queue_email(
        to_email=email,
        org=org,
        kind="invite",
        subject=f"{actor.full_name} invited you to {org.name}",
        body=(
            f"Hello,\n\n{actor.full_name} invited you to join {org.name} on {product} as "
            f"{role_label(role)}. The link works once, for {settings.INVITE_DAYS} days.\n\n"
            f"{settings.SITE_URL}/invite?token={raw}"
        ),
    )
    audit(request, "invites.sent" if created else "invites.resent", target=row, role=role)
    return row


def cancel_invite(request, invite_id) -> bool:
    row = Invite.objects.filter(pk=invite_id, org=request.user.org, accepted_at=None).first()
    if row is None:
        return False
    check_role(request.user.role, row.role)
    audit(request, "invites.cancelled", target=row, role=row.role)
    row.delete()
    return True


def open_invite(raw: str, *, lock: bool = False) -> Invite | None:
    rows = Invite.objects.select_related("org")
    if lock:
        rows = rows.select_for_update(of=("self",))
    row = rows.filter(token_hash=_digest(raw), accepted_at=None).first() if raw else None
    return row if row is not None and row.expires_at > timezone.now() else None
