"""Demo notes (picked up by demo/seed.py). get_or_create on a fixed title, so a second run adds nothing."""

from datetime import timedelta

from django.utils import timezone

from core.product import feature_on

from .models import Note

# (title, body, pinned, days ago, which demo account wrote it)
NOTES = [
    ("Welcome to the team space", "Pinned notes stay on top and everyone hears about them.", True, 1, 0),
    ("Launch checklist", "Domain, sign-up email, first five customers to call.", False, 3, 1),
    (
        "Questions from the Friday demo",
        "Two people asked about exports. One asked for dark mode.",
        False,
        9,
        2,
    ),
    ("Pricing ideas", "Try a flat team price first. Revisit after ten customers.", False, 16, 3),
    ("Interview notes: bakery owner", "Keeps orders in a paper book. Loses about two a week.", False, 24, 3),
    ("Backup drill", "Restored last night's copy in a test database. It took 20 minutes.", False, 38, 1),
]


def seed(ctx) -> int:
    if not ctx.is_main or not feature_on("notes"):
        return 0
    people = list(ctx.users.values())
    notes = Note.objects.for_org(ctx.org)
    for title, body, pinned, days, who in NOTES:
        note, created = notes.get_or_create(
            title=title, defaults={"body": body, "pinned": pinned, "author": people[who % len(people)]}
        )
        if created:
            when = timezone.now() - timedelta(days=days)
            notes.filter(pk=note.pk).update(created_at=when, updated_at=when)
    return len(NOTES)


def count(org) -> int:
    return Note.objects.for_org(org).count()
