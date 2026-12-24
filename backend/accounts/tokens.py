"""Single-use password links.

`issue()` makes a random token, stores only its SHA-256 and returns the link; older unused links stop
working. `check()` tells a valid link from an expired, used or invalid one, so the page can say which.
"""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import PasswordToken, User

OK, EXPIRED, USED, INVALID = "ok", "expired", "used", "invalid"
MESSAGES = {
    EXPIRED: "This link has expired. Ask for a new one.",
    USED: "This link has already been used.",
    INVALID: "This link is not valid.",
}


def digest(raw: str) -> str:
    return hashlib.sha256((raw or "").encode()).hexdigest()


def issue(user: User) -> str:
    now = timezone.now()
    PasswordToken.objects.filter(user=user, used_at=None).update(used_at=now)
    raw = secrets.token_urlsafe(32)
    PasswordToken.objects.create(
        user=user,
        token_hash=digest(raw),
        expires_at=now + timedelta(minutes=settings.PASSWORD_RESET_MINUTES),
    )
    return f"{settings.SITE_URL}/reset-password?token={raw}"


def check(raw: str, *, lock: bool = False) -> tuple[str, PasswordToken | None]:
    """(OK, token) for a usable link; otherwise (EXPIRED | USED | INVALID, None)."""
    rows = PasswordToken.objects.select_related("user")
    if lock:
        rows = rows.select_for_update(of=("self",))
    token = rows.filter(token_hash=digest(raw)).first() if raw else None
    if token is None or not token.user.is_active:
        return INVALID, None
    if token.used_at is not None:
        return USED, None
    if token.expires_at <= timezone.now():
        return EXPIRED, None
    return OK, token


def use(token: PasswordToken) -> None:
    """Mark this link used, and every other open link of the person with it."""
    PasswordToken.objects.filter(user_id=token.user_id, used_at=None).update(used_at=timezone.now())
