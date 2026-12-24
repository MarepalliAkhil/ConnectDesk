"""POST /api/contact: the contact form on /for-recruiters.

The message goes through the outbox to the author's address in shared/product.json. Anti-spam: a hidden
field people never fill in, a form that must have been open for at least 3 seconds, and a rate limit per
address. The audit log records only that a message was sent.
"""

import time

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from .audit import audit
from .product import get_product
from .views import PolicyAPIView

MIN_SECONDS = 3
MAX_SECONDS = 24 * 3600


class PostOnlyThrottle(ScopedRateThrottle):
    def allow_request(self, request, view):
        return request.method != "POST" or super().allow_request(request, view)


def _errors(data) -> dict:
    errors = {}
    name = str(data.get("name") or "").strip()
    email = str(data.get("email") or "").strip()
    message = str(data.get("message") or "").strip()
    if not 2 <= len(name) <= 80:
        errors["name"] = "Enter your name (2 to 80 characters)."
    try:
        validate_email(email)
    except DjangoValidationError:
        errors["email"] = "Enter a valid email address so the reply can reach you."
    if not 20 <= len(message) <= 2000:
        errors["message"] = "Write at least 20 characters (at most 2,000)."
    return errors


def looks_automated(data, now: float | None = None) -> bool:
    """The hidden "website" field is filled, or the form was sent too fast (or with no start time)."""
    if str(data.get("website") or "").strip():
        return True
    try:
        opened = float(data.get("started_at")) / 1000
    except (TypeError, ValueError):
        return True
    elapsed = (now or time.time()) - opened
    return not MIN_SECONDS <= elapsed <= MAX_SECONDS


class ContactView(PolicyAPIView):
    policy_action = "contact.send"
    throttle_classes = [PostOnlyThrottle]
    throttle_scope = "contact"

    def post(self, request):
        from notifications.services import queue_email

        data = request.data
        if looks_automated(data):
            # Answer like a success so automated senders learn nothing; nothing is sent.
            audit(request, "contact.blocked")
            return Response({"detail": "Thank you. Your message is on its way."}, status=202)
        errors = _errors(data)
        if errors:
            return Response(errors, status=400)
        product = get_product()
        to = product["author"].get("email", "")
        if not to:
            return Response({"detail": "The contact address is not set up yet."}, status=503)
        name, email = str(data["name"]).strip(), str(data["email"]).strip()
        body = (
            f"{name} ({email}) wrote through the {product['name']} contact form:\n\n"
            f"{str(data['message']).strip()}\n\nReply to {email} to answer."
        )
        queue_email(
            to_email=to, subject=f"{product['name']}: message from {name}", body=body, kind="contact_message"
        )
        audit(request, "contact.sent")
        return Response({"detail": "Thank you. Your message is on its way."}, status=202)
