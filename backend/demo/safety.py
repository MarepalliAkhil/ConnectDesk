"""What counts as demo data, and a deletion that can never touch a real row.

Demo tag: a row is demo when it belongs to the organisation marked `is_demo`, or to a person at
demo.example. Nothing else is ever deleted.

Before deleting, `delete_demo_data()` asks Django for the complete list of rows the deletion would remove
or change, cascades included, and checks every one. A single row that is not demo stops it, with nothing
changed. So a new module is covered by itself: its rows either hang off an organisation or a person, or the
reset refuses and says which model is in the way."""

from django.db import models, router, transaction
from django.db.models.deletion import Collector, ProtectedError, RestrictedError

from .access import DEMO_DOMAIN


class DemoResetRefused(Exception):
    """The reset would have deleted or changed something real. Nothing was changed."""


def demo_orgs():
    from orgs.models import Organisation

    return Organisation.objects.filter(is_demo=True)


def demo_users():
    from accounts.models import User

    return User.objects.filter(email__iendswith="@" + DEMO_DOMAIN)


class _Judge:
    def __init__(self):
        self.orgs = set(demo_orgs().values_list("pk", flat=True))
        self.users = set(demo_users().values_list("pk", flat=True))

    def is_demo(self, row: models.Model, depth: int = 0) -> bool:
        from accounts.models import User
        from orgs.models import Organisation

        if isinstance(row, Organisation):
            return row.pk in self.orgs
        if isinstance(row, User):
            return row.pk in self.users
        # The organisation decides, whoever wrote the row.
        if getattr(row, "org_id", None) is not None:
            return row.org_id in self.orgs
        links = [f for f in row._meta.concrete_fields if isinstance(f, models.ForeignKey)]
        owners = [f for f in links if f.related_model is User and getattr(row, f.attname) is not None]
        if owners:
            return all(getattr(row, f.attname) in self.users for f in owners)
        # A row that hangs off another row (a blacklisted token off its token): judge that one.
        parents = [getattr(row, f.name) for f in links if getattr(row, f.attname) is not None]
        return depth < 4 and bool(parents) and all(self.is_demo(p, depth + 1) for p in parents)


def _affected(querysets) -> list[models.Model]:
    """Every row that deleting `querysets` would delete or null a link on."""
    rows: list[models.Model] = []
    for qs in querysets:
        collector = Collector(using=router.db_for_write(qs.model), origin=qs)
        collector.collect(list(qs))
        for instances in collector.data.values():
            rows += instances
        for fast in collector.fast_deletes:
            rows += list(fast)
        for batches in collector.field_updates.values():
            for batch in batches:
                rows += list(batch)
    return rows


@transaction.atomic
def delete_demo_data() -> int:
    judge = _Judge()
    targets = [demo_orgs(), demo_users()]
    try:
        rows = _affected(targets)
        real = sorted({r._meta.label for r in rows if not judge.is_demo(r)})
        if real:
            raise DemoResetRefused(
                f"Reset stopped, nothing was changed: it would have touched real rows ({', '.join(real)})."
            )
        for qs in targets:
            qs.delete()
    except (ProtectedError, RestrictedError) as exc:
        raise DemoResetRefused(f"Reset stopped, nothing was changed: {str(exc.args[0])[:200]}") from exc
    return len(rows)
