from django.conf import settings
from django.core.cache import cache
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.response import Response

from core.audit import audit
from core.utils import paginate
from core.views import PolicyAPIView

from .models import EmailOutbox, Notification
from .services import bell, issue_ws_ticket, visible_notifications

# The log shows that these were sent, never their text: it holds a link that works for whoever opens it.
PRIVATE_KINDS = ("invite", "password_reset", "csat_survey")


def notification_dict(n: Notification) -> dict:
    return {
        "id": str(n.id),
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "read": n.read_at is not None,
        "created_at": n.created_at.isoformat(),
    }


class NotificationListView(PolicyAPIView):
    policy_action = "notifications.list"

    def get(self, request):
        now = timezone.now()
        qs = visible_notifications(request.user, now)
        unread = qs.filter(read_at=None)
        response = paginate(
            self, request, unread if request.query_params.get("unread") == "1" else qs, notification_dict
        )
        response.data["unread_count"] = unread.count()
        response.data["held_count"] = Notification.objects.filter(
            user=request.user, held_until__gt=now
        ).count()
        return response


class NotificationReleaseView(PolicyAPIView):
    """Show the notifications held for quiet hours now."""

    policy_action = "notifications.list"

    def post(self, request):
        now = timezone.now()
        rows = Notification.objects.filter(user=request.user, held_until__gt=now)
        return Response({"released": rows.update(held_until=now)})


class NotificationReadView(PolicyAPIView):
    policy_action = "notifications.read"

    def post(self, request, pk):
        note = get_object_or_404(Notification, pk=pk, user=request.user)
        if note.read_at is None:
            note.read_at = timezone.now()
            note.save(update_fields=["read_at"])
        return Response(notification_dict(note))


class NotificationReadAllView(PolicyAPIView):
    policy_action = "notifications.read"

    def post(self, request):
        rows = visible_notifications(request.user).filter(read_at=None)
        return Response({"updated": rows.update(read_at=timezone.now())})


class TestNotificationView(PolicyAPIView):
    """A notification to yourself, to see the toast and the bell work. Never emailed; 10 an hour."""

    policy_action = "notifications.test"

    def post(self, request):
        key = f"notifications:test:{request.user.pk}"
        count = cache.get(key, 0)
        if count >= 10:
            raise Throttled(detail="That is enough test notifications for this hour.")
        cache.set(key, count + 1, 3600)
        note = bell(
            request.user,
            org=request.user.org,
            kind="test_notification",
            title="Test notification",
            body="If you can see this, notifications work.",
            link="/notifications",
        )
        return Response(notification_dict(note), status=201)


class RealtimeTicketView(PolicyAPIView):
    policy_action = "realtime.ticket"

    def post(self, request):
        return Response(
            {"ticket": issue_ws_ticket(request.user), "expires_in": settings.WS_TICKET_TTL_SECONDS}
        )


def email_log_dict(e: EmailOutbox) -> dict:
    private = e.kind in PRIVATE_KINDS
    return {
        "id": str(e.id),
        "to_email": e.to_email,
        "kind": e.kind,
        "subject": e.subject,
        "body": "The text is hidden: it contains a private link." if private else e.body,
        "created_at": e.created_at.isoformat(),
        "sent_at": e.sent_at.isoformat() if e.sent_at else None,
        "status": e.status,
        "status_label": e.get_status_display(),
        "provider": e.provider,
        "attempts": e.attempts,
        "last_error": e.last_error,
        "hold_reason": e.hold_reason,
    }


class OutboxView(PolicyAPIView):
    """The organisation's email log: delivery status and why anything was held or failed."""

    policy_action = "outbox.list"

    def get(self, request):
        from .delivery import provider, status_counts

        rows = EmailOutbox.objects.filter(org=request.user.org)
        state = request.query_params.get("status", "").strip()
        response = paginate(self, request, rows.filter(status=state) if state else rows, email_log_dict)
        response.data["provider"] = provider()
        response.data["counts"] = status_counts(rows)
        return response


class OutboxRetryView(PolicyAPIView):
    policy_action = "outbox.retry"

    def post(self, request, pk):
        from .delivery import retry_failed

        email = get_object_or_404(EmailOutbox, pk=pk, org=request.user.org)
        try:
            retry_failed(email)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from None
        audit(request, "outbox.retry", target=email, kind=email.kind)
        email.refresh_from_db()
        return Response(email_log_dict(email))
