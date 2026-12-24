import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from core.product import get_product
from demo.access import is_demo_email

from .models import User

PHONE_RE = re.compile(r"^[+0-9 ()\-]{7,20}$")


def user_dict(user: User) -> dict:
    m = user.membership
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": m.role if m else None,
        "role_label": m.role_label if m else None,
        "org": {"id": str(m.org_id), "name": m.org.name, "is_demo": m.org.is_demo} if m else None,
        "org_count": user.memberships.filter(is_active=True).count(),
        "is_platform_admin": user.is_platform_admin,
        "dashboard": get_product()["home"],
    }


def check_password_rules(password: str, user: User, field: str = "password") -> None:
    try:
        validate_password(password, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({field: list(exc.messages)}) from None


class PasswordField(serializers.CharField):
    def __init__(self, **kwargs):
        super().__init__(max_length=128, trim_whitespace=False, write_only=True, **kwargs)


class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(min_length=2, max_length=120)
    organisation = serializers.CharField(min_length=2, max_length=120)
    email = serializers.EmailField(max_length=254)
    password = PasswordField()
    accept_terms = serializers.BooleanField(required=False, default=False)

    def validate_accept_terms(self, value: bool) -> bool:
        if not value:
            raise serializers.ValidationError("Accept the Terms and the Privacy Policy to create an account.")
        return value

    def validate_email(self, value: str) -> str:
        value = value.strip().lower()
        if is_demo_email(value):
            raise serializers.ValidationError("Use your own email address.")
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate(self, attrs):
        check_password_rules(attrs["password"], User(email=attrs["email"], full_name=attrs["full_name"]))
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = PasswordField()


class AcceptInviteSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)
    full_name = serializers.CharField(min_length=2, max_length=120, required=False)
    password = PasswordField()


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class PasswordResetConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)
    password = PasswordField()


class PasswordChangeSerializer(serializers.Serializer):
    current_password = PasswordField()
    new_password = PasswordField()


class ProfileSerializer(serializers.Serializer):
    full_name = serializers.CharField(min_length=2, max_length=120, required=False)
    job_title = serializers.CharField(max_length=120, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)

    def validate_phone(self, value: str) -> str:
        if value and not PHONE_RE.match(value):
            raise serializers.ValidationError("Use digits, spaces, +, - or brackets (7 to 20).")
        return value


class NotificationPrefsSerializer(serializers.Serializer):
    prefs = serializers.DictField(child=serializers.BooleanField(), required=False)

    def validate_prefs(self, value):
        from notifications.templates import CATEGORIES

        unknown = set(value) - set(CATEGORIES)
        if unknown:
            raise serializers.ValidationError(f"Unknown categories: {', '.join(sorted(unknown))}.")
        return value
