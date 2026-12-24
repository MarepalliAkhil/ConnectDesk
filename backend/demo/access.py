"""Demo mode: who the demo accounts are and what they may not do. Off by default (DEMO_MODE=false).

There are two fictional businesses, each with one demo account per role in shared/product.json. Visitors share
them, so they cannot change passwords, people, invites or settings; everything resets nightly."""

from django.conf import settings
from rest_framework.exceptions import PermissionDenied, ValidationError

from core.product import get_product, role_keys

DEMO_DOMAIN = "demo.example"  # .example is reserved (RFC 2606): no real mailbox can exist there
DEMO_UPLOAD_MAX_BYTES = 1024 * 1024


# key: name. The first one is where the plain demo buttons lead.
BUSINESSES = {"bluekite": "Bluekite Broadband", "marigold": "Marigold Kitchenware"}
MAIN = next(iter(BUSINESSES))


def demo_email(role: str, business: str = MAIN) -> str:
    """agent@demo.example, and agent.marigold@demo.example in the second business."""
    return f"{role}@{DEMO_DOMAIN}" if business == MAIN else f"{role}.{business}@{DEMO_DOMAIN}"


def is_demo_email(email: str) -> bool:
    return (email or "").lower().endswith("@" + DEMO_DOMAIN)


def is_demo_account(user) -> bool:
    return is_demo_email(getattr(user, "email", ""))


def deny_demo(user, what: str) -> None:
    """403 when a shared demo account tries something that would spoil the demo for others."""
    if is_demo_account(user):
        raise PermissionDenied(f"Demo accounts cannot {what}. Everything resets nightly.")


def check_demo_upload(user, upload, field: str = "file") -> None:
    if upload is not None and is_demo_account(user) and upload.size > DEMO_UPLOAD_MAX_BYTES:
        raise ValidationError({field: "In the shared demo accounts, files must be 1 MB or smaller."})


def demo_login_enabled() -> bool:
    """One-click sign-in needs both settings: the restrictions above belong to demo mode."""
    return settings.DEMO_MODE and settings.DEMO_LOGIN_ENABLED


def demo_account_for(role: str, business: str = MAIN):
    """The seeded account for a role, or None. Role and business pick one of the fixed demo addresses;
    nothing the caller sends is ever used as an email, so a real account cannot be reached."""
    from accounts.models import User

    if role not in role_keys() or business not in BUSINESSES:
        return None
    user = User.objects.filter(email=demo_email(role, business), is_active=True).first()
    if user is None or user.role != role or not user.org.is_demo:
        return None
    return user


def demo_config() -> dict:
    if not demo_login_enabled():
        return {"demo_login": False, "accounts": []}
    accounts = [
        {
            "role": r["key"],
            "label": r["label"],
            "description": r.get("description", ""),
            "ready": demo_account_for(r["key"]) is not None,
        }
        for r in get_product()["roles"]
    ]
    businesses = [{"key": key, "name": name} for key, name in BUSINESSES.items()]
    return {"demo_login": True, "accounts": accounts, "businesses": businesses}
