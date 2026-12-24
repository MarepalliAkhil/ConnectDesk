from django.conf import settings
from django.db import models

from orgs.scoping import OrgModel


class StoredFile(OrgModel):
    """An uploaded file kept in PostgreSQL: compressed, then encrypted (AES-GCM)."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    data = models.BinaryField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.original_name
