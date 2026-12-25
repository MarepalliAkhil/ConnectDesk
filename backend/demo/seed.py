"""Demo data. Safe to run again: it adds what is missing and duplicates nothing.

A module adds its own demo rows with a `demo_seed.py` that has `seed(ctx)`, called once per business; it must
only create rows in `ctx.org`, and a second run must change nothing. `ctx.users` maps each role to its demo
account."""

import os
import time
from collections import Counter
from dataclasses import dataclass

from django.db import transaction

from core.product import get_product
from core.tasks import module_hooks

from .access import BUSINESSES, MAIN, demo_email

NAMES = {
    "bluekite": ("Asha Verma", "Rohan Mehta", "Meera Iyer", "Kabir Nair", "Sara Thomas"),
    "marigold": ("Dev Kapoor", "Isha Rao", "Nikhil Menon", "Tara Joshi", "Farah Khan"),
}


@dataclass
class DemoContext:
    org: object
    users: dict
    business: str

    @property
    def is_main(self) -> bool:
        return self.business == MAIN


def _organisation(business: str):
    """The demo organisation of this name. A database seeded by an earlier version has one with another
    name: the first business takes it over."""
    from orgs.models import Organisation

    demo, name = Organisation.objects.filter(is_demo=True).order_by("created_at"), BUSINESSES[business]
    org = demo.filter(name=name).first()
    if org is None and business == MAIN:
        org = demo.exclude(name__in=BUSINESSES.values()).first()
        if org is not None:
            org.name = name
            org.save(update_fields=["name"])
    return org or Organisation.objects.create(name=name, is_demo=True)


def _people(org, business: str) -> dict:
    from accounts.models import User
    from notifications.models import Notification
    from orgs.models import Membership

    # Without DEMO_PASSWORD these accounts have no password at all: only the one-click buttons open them.
    password = os.environ.get("DEMO_PASSWORD", "").strip() or None
    users = {}
    for i, role in enumerate(r["key"] for r in get_product()["roles"]):
        email, names = demo_email(role, business), NAMES[business]
        user = User.objects.filter(email=email).first()
        if user is None:
            user = User.objects.create_user(
                email=email, full_name=names[i % len(names)], password=password, active_org=org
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
    return users


@transaction.atomic
def seed_demo(progress=None) -> dict:
    """`progress(business, section, count, seconds)` is told after each section, for the command's output."""
    out: Counter = Counter()
    for business in BUSINESSES:
        started = time.monotonic()
        org = _organisation(business)
        ctx = DemoContext(org=org, users=_people(org, business), business=business)
        out["people"] += len(ctx.users)
        if progress:
            progress(business, "people", len(ctx.users), time.monotonic() - started)
        for label, seed in module_hooks("demo_seed", "seed"):
            started = time.monotonic()
            made = seed(ctx)
            out[label] += made
            if progress:
                progress(business, label, made, time.monotonic() - started)
    return dict(out)


def demo_status() -> dict:
    """Counts of what exists, for the operator's Demo data box. Read only."""
    from core.product import role_keys

    from .access import demo_account_for
    from .safety import demo_orgs

    orgs = list(demo_orgs())
    rows = [
        {"label": label.replace("_", " ").capitalize(), "count": sum(count(org) for org in orgs)}
        for label, count in module_hooks("demo_seed", "count")
    ]
    found = {b: [r for r in role_keys() if demo_account_for(r, b)] for b in BUSINESSES}
    missing = [r for r in role_keys() if any(r not in roles for roles in found.values())]
    people = sum(len(roles) for roles in found.values())
    return {"rows": [{"label": "Demo accounts", "count": people}, *rows], "missing_roles": missing}
