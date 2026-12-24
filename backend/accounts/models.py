import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models

from core.crypto import blind_index
from core.fields import EncryptedTextField

_UNSET = object()


class UserManager(BaseUserManager):
    def get_by_natural_key(self, username):
        return self.get(email__iexact=(username or "").strip())

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required.")
        user = self.model(email=email.strip().lower(), **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        Profile.objects.create(user=user)
        return user


class User(AbstractBaseUser):
    """A person who signs in. What they may do is decided by their membership in the organisation they
    are working in, so the role is read from there and never stored here."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    full_name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)
    # The operator of this deployment. Only `manage.py bootstrap_admin` sets it; no API can.
    is_platform_admin = models.BooleanField(default=False, editable=False)
    active_org = models.ForeignKey(
        "orgs.Organisation", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        ordering = ["full_name"]

    def __str__(self) -> str:
        return self.full_name

    _membership = _UNSET

    @property
    def membership(self):
        """This person's active membership, or None. Looked up once per request (core.views)."""
        if self._membership is _UNSET:
            from orgs.services import active_membership

            self._membership = active_membership(self)
        return self._membership

    def forget_membership(self) -> None:
        self._membership = _UNSET

    @property
    def org(self):
        return self.membership.org if self.membership else None

    @property
    def role(self) -> str:
        return self.membership.role if self.membership else ""


class Profile(models.Model):
    """Personal details and settings. The phone number is encrypted at rest; its blind index lets you
    find a person by number without storing the number in clear text."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    job_title = models.CharField(max_length=120, blank=True, default="")
    phone = EncryptedTextField(blank=True, default="")
    phone_bidx = models.CharField(max_length=64, blank=True, default="", db_index=True)
    # {"updates": false, "quiet_enabled": true, ...}; a missing category means "on".
    notification_prefs = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def set_phone(self, phone: str) -> None:
        self.phone = (phone or "").strip()
        self.phone_bidx = blind_index(self.phone, "phone")


class PasswordToken(models.Model):
    """A single-use link to choose a new password. Only the SHA-256 of the token is stored, so a copy of
    the database cannot be used to reset anyone's password."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="password_tokens")
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
