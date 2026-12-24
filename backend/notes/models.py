from django.conf import settings
from django.db import models

from orgs.scoping import OrgModel


class Note(OrgModel):
    """The example module. OrgModel gives every row an organisation and a manager that insists on one."""

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    title = models.CharField(max_length=160)
    body = models.TextField(blank=True, default="")
    pinned = models.BooleanField(default=False)
    attachment = models.ForeignKey(
        "files.StoredFile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(OrgModel.Meta):
        ordering = ["-pinned", "-updated_at"]
        indexes = [models.Index(fields=["org", "-updated_at"], name="note_org_recent")]

    def __str__(self) -> str:
        return self.title
