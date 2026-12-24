from django.http import HttpResponse
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from .auth import SAFE_METHODS, enforce_csrf
from .permissions import PolicyPermission
from .tasks import module_hooks, run_nightly, run_tick
from .utils import IgnoreClientContentNegotiation, paginate


class OrgChanged(APIException):
    status_code = 409
    # The code goes in the body: the page recognises it and offers to reload.
    default_detail = {
        "detail": "You switched organisation in another tab. Reload this page to carry on.",
        "code": "org_changed",
    }


class PolicyAPIView(APIView):
    """Base view: policy permission and CSRF on every unsafe method.

    The page sends the organisation it is showing in X-Org. If the person has since switched in another
    tab, the request is refused instead of quietly landing in the wrong organisation.
    """

    permission_classes = [PolicyPermission]
    enforce_csrf = True
    check_org_header = True

    def initial(self, request, *args, **kwargs):
        if self.enforce_csrf and request.method not in SAFE_METHODS:
            enforce_csrf(request)
        user = request.user
        if user.is_authenticated:
            user.forget_membership()  # always the role as it is now
        super().initial(request, *args, **kwargs)
        shown = request.headers.get("X-Org", "")
        if self.check_org_header and shown and user.is_authenticated and shown != str(user.org.pk):
            raise OrgChanged()


class PingView(PolicyAPIView):
    """Keep-alive and health check. Must not touch the database."""

    policy_action = "system.ping"
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        response = Response({"status": "ok"})
        response["Cache-Control"] = "no-store"
        return response


class InternalView(PolicyAPIView):
    authentication_classes = []
    enforce_csrf = False  # machine-to-machine; protected by the secret header


class TickView(InternalView):
    policy_action = "system.tick"

    def post(self, request):
        return Response(run_tick())


class NightlyView(InternalView):
    policy_action = "system.nightly"

    def post(self, request):
        return Response(run_nightly(demo_reset="background"))


class RobotsView(PolicyAPIView):
    policy_action = "seo.robots"
    authentication_classes = []
    content_negotiation_class = IgnoreClientContentNegotiation

    def get(self, request):
        from .policy import ANONYMOUS, load_policy

        private = {"/api/", "/reset-password", "/invite", "/survey", "/widget"}
        for route, entry in load_policy()["routes"].items():
            if ANONYMOUS not in entry["allowed"]:
                private.add("/" + route.strip("/").split("/")[0])
        lines = ["User-agent: *", "Allow: /", *(f"Disallow: {p}" for p in sorted(private))]
        return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")


class AuditListView(PolicyAPIView):
    policy_action = "audit.list"

    def get(self, request):
        from .models import AuditLog

        qs = AuditLog.objects.filter(org=request.user.org).select_related("actor")
        action = request.query_params.get("action", "").strip()
        if action:
            qs = qs.filter(action__startswith=action)

        def row(entry):
            return {
                "id": str(entry.id),
                "action": entry.action,
                "actor": entry.actor.email if entry.actor else None,
                "target_type": entry.target_type,
                "target_id": entry.target_id,
                "ip_address": entry.ip_address,
                "meta": entry.meta,
                "created_at": entry.created_at.isoformat(),
            }

        return paginate(self, request, qs, row)


class DashboardView(PolicyAPIView):
    """Tiles and charts from every module that has a `dashboard.py` with `widgets(user)`; each module
    decides what this person may see."""

    policy_action = "dashboard.read"

    def get(self, request):
        tiles, charts = [], []
        for _, widgets in module_hooks("dashboard", "widgets"):
            part = widgets(request.user)
            tiles += part.get("tiles", [])
            charts += part.get("charts", [])
        return Response({"tiles": tiles, "charts": charts})
