import re

from django.conf import settings
from django.db import models

from core.crypto import blind_index
from core.fields import EncryptedTextField
from orgs.scoping import OrgModel


def phone_key(phone: str) -> str:
    """The last ten digits, so +91 98765 43210, 098765-43210 and 9876543210 are the same number."""
    return re.sub(r"\D", "", phone or "")[-10:]


def email_index(email: str) -> str:
    return blind_index(email, "contact-email")


def phone_index(phone: str) -> str:
    return blind_index(phone_key(phone), "contact-phone")


class Company(OrgModel):
    name = models.CharField(max_length=160)
    domain = models.CharField(max_length=120, blank=True, default="")
    plan = models.CharField(max_length=60, blank=True, default="")
    size = models.PositiveIntegerField(null=True, blank=True)  # people
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(OrgModel.Meta):
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Contact(OrgModel):
    """A customer. Email and phone are encrypted at rest; the blind indexes find a person by an exact
    address or number, and pair up duplicates, without either being stored in clear text."""

    name = models.CharField(max_length=160)
    email = EncryptedTextField(blank=True, default="")
    email_bidx = models.CharField(max_length=64, blank=True, default="", db_index=True)
    phone = EncryptedTextField(blank=True, default="")
    phone_bidx = models.CharField(max_length=64, blank=True, default="", db_index=True)
    company = models.ForeignKey(Company, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    tags = models.JSONField(default=list, blank=True)
    language = models.CharField(max_length=40, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(OrgModel.Meta):
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def first_name(self) -> str:
        return (self.name.split() or [""])[0]

    def save(self, *args, **kwargs):
        # The indexes always follow the values, whoever saves the row.
        self.email_bidx = email_index(self.email)
        self.phone_bidx = phone_index(self.phone)
        super().save(*args, **kwargs)


class ContactNote(OrgModel):
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="+")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]
