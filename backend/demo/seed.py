"""Demo data. Safe to run again: it adds what is missing and duplicates nothing.

A module adds its own demo rows with a `demo_seed.py` that has `seed(ctx)`; it must only create rows in
`ctx.org`, and use get_or_create so that a second run changes nothing. `ctx.users` maps each role to its
demo account."""

import os
from dataclasses import dataclass

from django.db import transaction

from core.product import get_product
from core.tasks import module_hooks

from .access import demo_email

NAMES = ("Asha Verma", "Rohan Mehta", "Meera Iyer", "Kabir Nair", "Sara Thomas", "Dev Kapoor", "Isha Rao")


@dataclass
class DemoContext:
    org: object
    users: dict


@transaction.atomic
def seed_demo() -> dict:
    from accounts.models import User
    from notifications.models import Notification
    from orgs.models import Membership, Organisation

    org, _ = Organisation.objects.get_or_create(is_demo=True, defaults={"name": "Northwind Demo"})
    # Without DEMO_PASSWORD these accounts have no password at all: only the one-click buttons open them.
    password = os.environ.get("DEMO_PASSWORD", "").strip() or None
    users = {}
    for i, role in enumerate(r["key"] for r in get_product()["roles"]):
        user = User.objects.filter(email=demo_email(role)).first()
        if user is None:
            user = User.objects.create_user(
                email=demo_email(role), full_name=NAMES[i % len(NAMES)], password=password, active_org=org
            )
        Membership.objects.get_or_create(org=org, user=user, defaults={"role": role})
        Notification.objects.get_or_create(
            user=user,
            org=org,
            kind="demo_welcome",
            defaults={
                "title": "Welcome to the demo",
                "body": "Look around and change what you like. It is all made up, and resets nightly.",
                "link": get_product()["home"],
            },
        )
        users[role] = user
    out = {"people": len(users)}
    ctx = DemoContext(org=org, users=users)
    for label, seed in module_hooks("demo_seed", "seed"):
        out[label] = seed(ctx)
    return out


def demo_status() -> dict:
    """Counts of what exists, for the operator's Demo data box. Read only."""
    from core.product import role_keys

    from .access import demo_account_for
    from .safety import demo_orgs

    org = demo_orgs().first()
    rows = [
        {"label": label.replace("_", " ").capitalize(), "count": count(org) if org else 0}
        for label, count in module_hooks("demo_seed", "count")
    ]
    missing = [r for r in role_keys() if demo_account_for(r) is None]
    people = len(role_keys()) - len(missing)
    return {"rows": [{"label": "Demo accounts", "count": people}, *rows], "missing_roles": missing}
