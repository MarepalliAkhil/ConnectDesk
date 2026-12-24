import hashlib

from django.conf import settings
from django.contrib.auth import authenticate
from django.core.cache import cache
from django.db import transaction
from django.middleware.csrf import get_token
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from core.audit import audit
from core.auth import clear_auth_cookies, set_auth_cookies
from core.product import role_label
from core.views import PolicyAPIView
from demo.access import deny_demo, is_demo_account
from orgs.services import create_organisation, join, open_invite

from . import tokens
from .models import Profile, User
from .serializers import (
    AcceptInviteSerializer,
    LoginSerializer,
    NotificationPrefsSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    ProfileSerializer,
    RegisterSerializer,
    check_password_rules,
    user_dict,
)
from .services import revoke_sessions, send_password_changed, send_password_reset, send_welcome

LOCKED_OUT = "Too many failed attempts. Try again in 15 minutes."
NO_ORGANISATION = (
    "This account does not belong to an organisation any more. Ask its admin to invite you again."
)


def signed_in_response(user: User, status_code: int = 200) -> Response:
    refresh = RefreshToken.for_user(user)
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])
    response = Response({"user": user_dict(user)}, status=status_code)
    set_auth_cookies(response, refresh)
    return response


def end_session(request) -> None:
    """Revoke the refresh token in the request's cookie, if there is one."""
    raw = request.COOKIES.get(settings.REFRESH_COOKIE)
    if raw:
        try:
            RefreshToken(raw).blacklist()
        except TokenError:
            pass


# ---------------------------------------------------------------- sign-in with a lockout per account
def _email_key(prefix: str, email: str) -> str:
    """The cache never holds the address itself."""
    return f"{prefix}:{hashlib.sha256(email.strip().lower().encode()).hexdigest()}"


def _count(key: str, seconds: int) -> int:
    cache.add(key, 0, seconds)
    try:
        return cache.incr(key)
    except ValueError:  # expired between add and incr
        cache.set(key, 1, seconds)
        return 1


def check_credentials(request, email: str, password: str) -> tuple[User | None, Response | None]:
    """(user, None), or (None, the refusal). Five wrong passwords lock the address for 15 minutes,
    counted before the password is checked so parallel guesses cannot slip through."""
    key = _email_key("login-fail", email)
    domain = email.split("@")[-1]
    if _count(key, settings.LOGIN_LOCK_SECONDS) > settings.LOGIN_MAX_FAILURES:
        audit(request, "auth.login_locked", org=None, email_domain=domain)
        return None, Response({"detail": LOCKED_OUT}, status=429)
    user = authenticate(request._request, username=email, password=password)
    if user is None:
        audit(request, "auth.login_failed", org=None, email_domain=domain)
        return None, Response({"detail": "Invalid email or password."}, status=401)
    cache.delete(key)
    return user, None


class CsrfView(PolicyAPIView):
    policy_action = "auth.csrf"
    authentication_classes = []

    def get(self, request):
        get_token(request._request)
        return Response({"detail": "CSRF cookie set."})


class RegisterView(PolicyAPIView):
    """Self-service sign-up: a new account and a new organisation, with the person as its admin."""

    policy_action = "auth.register"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "register"

    @transaction.atomic
    def post(self, request):
        data = RegisterSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        user = User.objects.create_user(email=v["email"], full_name=v["full_name"], password=v["password"])
        org = create_organisation(v["organisation"], user)
        audit(request, "auth.register", actor=user, target=user, org=org)
        send_welcome(user)
        return signed_in_response(user, status.HTTP_201_CREATED)


class LoginView(PolicyAPIView):
    policy_action = "auth.login"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
    check_org_header = False

    def post(self, request):
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user, refusal = check_credentials(request, **data.validated_data)
        if refusal is not None:
            return refusal
        if not user.role:
            return Response({"detail": NO_ORGANISATION}, status=403)
        audit(request, "auth.login", actor=user, target=user)
        return signed_in_response(user)


class LogoutView(PolicyAPIView):
    policy_action = "auth.logout"
    check_org_header = False

    def post(self, request):
        end_session(request)
        if request.user.is_authenticated:
            audit(request, "auth.logout")
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_auth_cookies(response)
        return response


class RefreshView(PolicyAPIView):
    policy_action = "auth.refresh"
    authentication_classes = []

    def post(self, request):
        serializer = TokenRefreshSerializer(
            data={"refresh": request.COOKIES.get(settings.REFRESH_COOKIE) or ""}
        )
        try:
            serializer.is_valid(raise_exception=True)
        except (TokenError, InvalidToken, AuthenticationFailed, serializers.ValidationError):
            return self._expired()
        except User.DoesNotExist:  # the account is gone (a demo reset)
            return self._expired()
        response = Response({"detail": "Refreshed."})
        set_auth_cookies(response, RefreshToken(serializer.validated_data["refresh"]))
        return response

    def _expired(self) -> Response:
        response = Response({"detail": "Session expired."}, status=401)
        clear_auth_cookies(response)
        return response


class MeView(PolicyAPIView):
    policy_action = "auth.me"
    check_org_header = False

    def get(self, request):
        return Response({"user": user_dict(request.user)})


# ---------------------------------------------------------------- invites
class InviteCheckView(PolicyAPIView):
    """GET ?token=: what the link is for, and whether the person needs a new account."""

    policy_action = "invites.check"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset_check"

    def get(self, request):
        row = open_invite(request.query_params.get("token", ""))
        if row is None:
            return Response({"status": "invalid"})
        return Response(
            {
                "status": "ok",
                "organisation": row.org.name,
                "email": row.email,
                "role_label": role_label(row.role),
                "has_account": User.objects.filter(email=row.email).exists(),
            }
        )


class InviteAcceptView(PolicyAPIView):
    """Join with the link. New people choose a name and password; people who already have an account
    prove it is theirs with their password."""

    policy_action = "invites.accept"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
    check_org_header = False

    def post(self, request):
        data = AcceptInviteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        with transaction.atomic():
            row = open_invite(v["token"], lock=True)
            if row is None:
                detail = "This invite has expired, was cancelled or was already used. Ask for a new one."
                return Response({"detail": detail, "code": "invalid"}, status=400)
            if User.objects.filter(email=row.email).exists():
                user, refusal = check_credentials(request, row.email, v["password"])
                if refusal is not None:
                    return refusal
            else:
                name = v.get("full_name")
                if not name:
                    return Response({"full_name": ["Enter your name."]}, status=400)
                check_password_rules(v["password"], User(email=row.email, full_name=name))
                user = User.objects.create_user(email=row.email, full_name=name, password=v["password"])
            join(row.org, user, row.role)
            row.accepted_at = timezone.now()
            row.save(update_fields=["accepted_at"])
            audit(request, "invites.accepted", actor=user, target=row, role=row.role)
        end_session(request)
        return signed_in_response(user, status.HTTP_201_CREATED)


# ---------------------------------------------------------------- passwords
class PasswordResetRequestView(PolicyAPIView):
    """The answer is always the same, so nobody can learn which addresses have accounts. Limited per IP
    (throttle) and per address (quietly)."""

    policy_action = "auth.password_reset"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    def post(self, request):
        data = PasswordResetRequestSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        email = data.validated_data["email"].strip()
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None and not is_demo_account(user):
            if _count(_email_key("pwreset", email), 3600) <= settings.PASSWORD_RESET_PER_EMAIL_PER_HOUR:
                send_password_reset(user)
                audit(request, "auth.password_reset_requested", actor=user, target=user, org=None)
        detail = "If an account exists, we've emailed a reset link."
        return Response({"detail": detail}, status=status.HTTP_202_ACCEPTED)


class PasswordResetCheckView(PolicyAPIView):
    policy_action = "auth.password_reset_check"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset_check"

    def get(self, request):
        state, _ = tokens.check(request.query_params.get("token", ""))
        return Response({"status": state, "detail": tokens.MESSAGES.get(state, "")})


class PasswordResetConfirmView(PolicyAPIView):
    policy_action = "auth.password_reset_confirm"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset_check"

    @transaction.atomic
    def post(self, request):
        data = PasswordResetConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        state, token = tokens.check(data.validated_data["token"], lock=True)
        if token is None:
            return Response({"detail": tokens.MESSAGES[state], "code": state}, status=400)
        user = token.user
        deny_demo(user, "change the password")
        check_password_rules(data.validated_data["password"], user)
        user.set_password(data.validated_data["password"])
        user.save(update_fields=["password"])
        tokens.use(token)
        revoke_sessions(user)
        cache.delete(_email_key("login-fail", user.email))
        audit(request, "auth.password_reset_completed", actor=user, target=user, org=None)
        send_password_changed(user, how="with a reset link")
        return Response({"detail": "Password updated. You can sign in now."})


class PasswordChangeView(PolicyAPIView):
    policy_action = "profile.password"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @transaction.atomic
    def post(self, request):
        user = request.user
        deny_demo(user, "change the password")
        data = PasswordChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if not user.check_password(data.validated_data["current_password"]):
            return Response({"current_password": ["That is not your current password."]}, status=400)
        check_password_rules(data.validated_data["new_password"], user, "new_password")
        user.set_password(data.validated_data["new_password"])
        user.save(update_fields=["password"])
        revoke_sessions(user)  # every other device; this one gets fresh cookies below
        audit(request, "profile.password_changed", target=user)
        send_password_changed(user, how="from your profile")
        return signed_in_response(user)


# ---------------------------------------------------------------- profile
def profile_dict(user: User) -> dict:
    from notifications.quiet import from_prefs
    from notifications.templates import CATEGORIES

    profile, _ = Profile.objects.get_or_create(user=user)
    prefs = profile.notification_prefs or {}
    return {
        **user_dict(user),
        "job_title": profile.job_title,
        "phone": profile.phone,
        "notification_categories": [
            {"key": k, "label": v, "on": prefs.get(k, True) is not False} for k, v in CATEGORIES.items()
        ],
        "quiet_hours": from_prefs(prefs),
    }


class ProfileView(PolicyAPIView):
    policy_actions = {"GET": "profile.read", "PATCH": "profile.update"}

    def get(self, request):
        return Response(profile_dict(request.user))

    @transaction.atomic
    def patch(self, request):
        user = request.user
        deny_demo(user, "change the profile")
        data = ProfileSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        profile, _ = Profile.objects.get_or_create(user=user)
        if "full_name" in v:
            user.full_name = v["full_name"]
            user.save(update_fields=["full_name"])
        if "job_title" in v:
            profile.job_title = v["job_title"].strip()
        if "phone" in v:
            profile.set_phone(v["phone"])
        profile.save()
        audit(request, "profile.update", target=user, fields=sorted(v))
        return Response(profile_dict(user))


class NotificationPrefsView(PolicyAPIView):
    policy_action = "profile.notifications"

    def put(self, request):
        from notifications.quiet import validate

        data = NotificationPrefsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        quiet = validate(request.data.get("quiet") or {})
        profile, _ = Profile.objects.get_or_create(user=request.user)
        profile.notification_prefs = {
            **(profile.notification_prefs or {}),
            **data.validated_data.get("prefs", {}),
            **quiet,
        }
        profile.save(update_fields=["notification_prefs", "updated_at"])
        return Response(profile_dict(request.user))
