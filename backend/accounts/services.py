from django.conf import settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from core.product import get_product
from notifications.services import notify, queue_email

from . import tokens
from .models import User


def send_password_reset(user: User) -> None:
    queue_email(
        to_email=user.email,
        user=user,
        kind="password_reset",
        subject=f"Reset your {get_product()['name']} password",
        body=(
            f"Hi {user.full_name},\n\nUse this link within {settings.PASSWORD_RESET_MINUTES} minutes to "
            "choose a new password. It works once.\n\nIf you did not ask for this, you can ignore this "
            f"email: your password stays the same.\n\n{tokens.issue(user)}"
        ),
    )


def send_welcome(user: User) -> None:
    queue_email(
        to_email=user.email,
        user=user,
        kind="welcome",
        subject=f"Welcome to {get_product()['name']}",
        body=f"Hi {user.full_name},\n\nYour account is ready.\n\n{settings.SITE_URL}{get_product()['home']}",
    )


def send_password_changed(user: User, *, how: str) -> None:
    notify(
        user,
        org=None,
        kind="password_changed",
        title="Your password was changed",
        body=(
            f"Your password was changed {how}. Every other device was signed out. If this was not you, "
            "reset it from the sign-in page now."
        ),
        link="/profile",
    )


def revoke_sessions(user: User) -> int:
    """Sign the person out everywhere: no refresh token they hold works again."""
    open_tokens = OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True)
    rows = BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=t) for t in open_tokens], ignore_conflicts=True
    )
    return len(rows)
