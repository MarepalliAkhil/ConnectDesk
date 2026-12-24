"""Tell people things: `notify()` for the bell, a live toast and (if they want it) an email;
`queue_email()` for an email on its own."""

import json
import logging
import secrets

from asgiref.sync import async_to_sync
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import EmailOutbox, Notification

log = logging.getLogger(__name__)
_CURRENT = object()

# Kinds that go out whatever a person's email preferences and quiet hours say, besides account emails.
# Add a product's own (for example "appointment_today") here.
# A missed deadline reaches the supervisor even at night: an escalation nobody sees is not one.
ESSENTIAL_KINDS: frozenset[str] = frozenset({"sla_breached"})


def queue_email(
    *,
    to_email: str,
    subject: str,
    body: str,
    kind: str,
    user=None,
    org=None,
    attachment: tuple | None = None,
    schedule_send: bool = True,
    send_after=None,
) -> EmailOutbox:
    """Write an email to the outbox (branded HTML plus plain text) and hand it to the delivery service,
    which sends it after the transaction commits. A link on the last line becomes the button.

    `org`: the organisation whose admins may see it in their email log. Leave it out for account emails.
    `attachment`: an optional (filename, content type, text) tuple, for example an .ics invite.
    `schedule_send=False` leaves the sending to the caller; `send_after` waits until then (quiet hours).
    """
    from .delivery import SAFETY_NET, schedule
    from .templates import render

    name, ctype, content = attachment or ("", "", "")
    plain, html_body = render(kind=kind, subject=subject, body=body)
    email = EmailOutbox.objects.create(
        user=user,
        org=org,
        to_email=to_email,
        subject=subject[:200],
        body=plain,
        html_body=html_body,
        kind=kind,
        attachment_name=name[:120],
        attachment_type=ctype[:60],
        attachment=content,
        next_attempt_at=send_after or timezone.now() + SAFETY_NET,
    )
    if schedule_send and send_after is None:
        schedule(email)
    return email


def wants_email(user, kind: str) -> bool:
    """Account emails always go; every other category can be switched off on the profile."""
    from .templates import category_for

    category = category_for(kind)
    if category == "account" or kind in ESSENTIAL_KINDS:
        return True
    from accounts.models import Profile

    prefs = Profile.objects.filter(user_id=user.pk).values_list("notification_prefs", flat=True).first() or {}
    return prefs.get(category, True) is not False


def notify(user, *, kind: str, title: str, body: str = "", link: str = "", email: bool = True, org=_CURRENT):
    """Bell notification, live toast and (by default) an email.

    `org` is the organisation it is about: the person's current one by default, None for their account.
    During the person's quiet hours a non-essential notification and its email wait until they end.
    """
    from .quiet import hold_until

    if org is _CURRENT:
        org = user.org
    held = hold_until(user, kind)
    note = bell(user, org=org, kind=kind, title=title, body=body, link=link, held_until=held)
    if email and wants_email(user, kind):
        queue_email(
            to_email=user.email,
            user=user,
            org=org,
            kind=kind,
            subject=title,
            body=f"Hi {user.full_name},\n\n{body}\n\n{settings.SITE_URL}{link}",
            send_after=held,
        )
    return note


def bell(user, *, org, kind: str, title: str, body: str = "", link: str = "", held_until=None):
    from .quiet import is_essential

    note = Notification.objects.create(
        user=user, org=org, kind=kind, title=title[:160], body=body, link=link[:200], held_until=held_until
    )
    payload = {
        "id": str(note.id),
        "org": str(org.pk) if org else None,
        "kind": kind,
        "title": note.title,
        "body": note.body[:200],
        "link": note.link,
        "held": held_until is not None,  # the bell count updates, but no toast pops up in quiet hours
        "essential": is_essential(kind),
    }
    # After the commit, so the page's refresh already sees the row.
    transaction.on_commit(lambda: push_realtime(user.pk, org.pk if org else None, payload))
    return note


def visible_notifications(user, now=None):
    """The bell: this organisation's and the account's own, except those held for quiet hours."""
    now = now or timezone.now()
    return (
        Notification.objects.filter(user=user)
        .filter(Q(org=user.org) | Q(org=None))
        .filter(Q(held_until=None) | Q(held_until__lte=now))
    )


# ---------------------------------------------------------------- live updates
def group_name(user_id, org_id=None) -> str:
    """One WebSocket group per person and organisation, and one for their account."""
    parts = [str(user_id), str(org_id)] if org_id else [str(user_id)]
    return "user_" + "_".join(p.replace("-", "") for p in parts)


def push_realtime(user_id, org_id, payload: dict) -> None:
    push_group(group_name(user_id, org_id), payload)


def push_group(group: str, payload: dict) -> None:
    try:
        from channels.layers import get_channel_layer

        layer = get_channel_layer()
        if layer is not None:
            async_to_sync(layer.group_send)(group, {"type": "notify", "payload": payload})
    except Exception:  # live updates are best effort; the page also polls
        log.debug("Live push failed", exc_info=True)


def issue_ws_ticket(user) -> str:
    return issue_ticket_for([group_name(user.pk), group_name(user.pk, user.org.pk)])


def issue_ticket_for(groups: list[str]) -> str:
    """A single-use ticket for exactly these groups (a website visitor gets only their own chat's)."""
    ticket = secrets.token_urlsafe(32)
    cache.set(f"ws-ticket:{ticket}", json.dumps(groups), settings.WS_TICKET_TTL_SECONDS)
    return ticket


def redeem_ws_ticket(ticket: str) -> list[str]:
    """The groups to join. Single use: the ticket is deleted the first time it is redeemed."""
    key = f"ws-ticket:{ticket}"
    groups = cache.get(key) if ticket else None
    if groups is None or not cache.delete(key):
        return []
    return json.loads(groups)
