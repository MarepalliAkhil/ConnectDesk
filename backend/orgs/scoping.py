"""Organisation scoping (multi-tenancy), closed by default.

Every business model inherits `OrgModel`, so every row belongs to one organisation. `Model.objects` then
refuses to run a query until it is told which organisation it is for:

    Note.objects.for_org(user.org).filter(...)     the normal way
    Note.objects.filter(...)                       raises UnscopedQuery
    Note.everything.filter(...)                    every organisation: cron jobs and migrations only

A forgotten scope is therefore an error in the first test that runs it, not a data leak in production.
`tests/test_org_scoping.py` also lists the few files allowed to say `.everything`.
"""

import uuid

from django.db import models


class UnscopedQuery(RuntimeError):
    pass


class OrgQuerySet(models.QuerySet):
    """Remembers its organisation: rows created through it belong to that organisation."""

    _org = None

    def _clone(self):
        clone = super()._clone()
        clone._org = self._org
        return clone

    def _check(self, obj) -> None:
        if self._org is None:
            return
        if obj.org_id is None:
            obj.org = self._org
        elif obj.org_id != self._org.pk:
            raise ValueError("This row belongs to another organisation.")

    def create(self, **kwargs):
        if self._org is not None:
            if kwargs.setdefault("org", self._org) != self._org:
                raise ValueError("This row belongs to another organisation.")
        return super().create(**kwargs)

    def bulk_create(self, objs, *args, **kwargs):
        objs = list(objs)
        for obj in objs:
            self._check(obj)
        return super().bulk_create(objs, *args, **kwargs)


class OrgManager(models.Manager):
    def get_queryset(self):
        raise UnscopedQuery(
            f"{self.model.__name__}.objects needs an organisation: use "
            f"{self.model.__name__}.objects.for_org(user.org)."
        )

    def for_org(self, org) -> OrgQuerySet:
        if org is None:
            raise UnscopedQuery("for_org() was given no organisation.")
        qs = OrgQuerySet(self.model, using=self._db).filter(org=org)
        qs._org = org
        return qs


class OrgModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    org = models.ForeignKey("orgs.Organisation", on_delete=models.CASCADE, related_name="+")

    objects = OrgManager()
    everything = models.Manager()

    class Meta:
        abstract = True
        # Django itself (cascades, related objects) uses the plain manager.
        base_manager_name = "everything"
        default_manager_name = "everything"
