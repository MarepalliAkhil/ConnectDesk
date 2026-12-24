from django.conf import settings
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core.audit import audit
from core.product import role_keys
from core.views import PolicyAPIView

from .access import BUSINESSES, MAIN, demo_account_for, demo_config, demo_login_enabled


class DemoConfigView(PolicyAPIView):
    policy_action = "demo.config"
    authentication_classes = []

    def get(self, request):
        return Response(demo_config())


class DemoLoginThrottle(ScopedRateThrottle):
    """Per visitor IP, signed in or not: switching accounts must not reset the count."""

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class DemoLoginView(PolicyAPIView):
    """One-click sign-in to a seeded demo account, chosen by role. Someone already signed in is signed out
    properly first."""

    policy_action = "auth.demo_login"
    throttle_classes = [DemoLoginThrottle]
    throttle_scope = "demo_login"
    check_org_header = False

    def post(self, request):
        from accounts.views import end_session, signed_in_response

        if not demo_login_enabled():
            return Response({"detail": "One-click demo sign-in is switched off."}, status=404)
        role = str(request.data.get("role") or "")
        if role not in role_keys():
            return Response({"role": ["Choose one of the demo roles."]}, status=400)
        business = str(request.data.get("business") or MAIN)
        if business not in BUSINESSES:
            return Response({"business": ["Choose one of the demo businesses."]}, status=400)
        user = demo_account_for(role, business)
        if user is None:
            detail = "The demo accounts are not set up on this server yet. Please try again later."
            return Response({"detail": detail, "code": "demo_accounts_missing"}, status=409)
        if request.user.is_authenticated:
            end_session(request)
            audit(request, "auth.logout", reason="demo_switch")
        audit(request, "auth.demo_login", actor=user, target=user, role=role)
        return signed_in_response(user)


class DemoDataView(PolicyAPIView):
    """The operator's Demo data box. POST {"confirm": "RESET"} rebuilds the demo in the background."""

    policy_actions = {"GET": "platform.demo_status", "POST": "platform.demo_reset"}

    def get(self, request):
        from .reset import last_reset
        from .seed import demo_status

        return Response({**demo_status(), "demo_mode": settings.DEMO_MODE, "reset": last_reset()})

    def post(self, request):
        from .reset import start_reset_in_background

        if not settings.DEMO_MODE:
            return Response({"detail": "Demo mode is off (DEMO_MODE)."}, status=409)
        if request.data.get("confirm") != "RESET":
            return Response({"confirm": ["Type RESET to confirm."]}, status=400)
        state = start_reset_in_background()
        if state == "started":
            audit(request, "demo.reset_requested")
        return Response({"state": state}, status=202)
