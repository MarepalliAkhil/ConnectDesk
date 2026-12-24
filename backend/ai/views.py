"""Assistant endpoints. Every one is a policy view; ownership and organisation are checked in the query."""

import json
from datetime import timedelta

from django.db.models import Count, Sum
from django.http import Http404, StreamingHttpResponse
from django.utils import timezone
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core.audit import audit
from core.views import PolicyAPIView
from demo.access import deny_demo

from . import agents, control, orchestrator, tools
from .models import AICall, AIProposal, ProposalStatus


class StatusView(PolicyAPIView):
    policy_action = "ai.status"

    def get(self, request):
        s = control.get_settings(request.user.org)
        on = [a for a in agents.allowed_agents(request.user) if s.agents.get(a)]
        available = bool(s.enabled and control.provider_configured() and on)
        return Response({"available": available, "consent": control.consent_state(request.user)})


class EventStreamRenderer(BaseRenderer):
    """Lets a browser ask for `text/event-stream`; errors before the stream starts are JSON text."""

    media_type = "text/event-stream"
    format = "sse"
    charset = "utf-8"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return json.dumps(data, default=str).encode("utf-8")


class ChatView(PolicyAPIView):
    policy_action = "ai.chat"
    renderer_classes = [JSONRenderer, EventStreamRenderer]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "assistant"

    def post(self, request):
        message = str(request.data.get("message") or "").strip()
        if not message:
            return Response({"message": ["Type a question."]}, status=400)
        if len(message) > orchestrator.MAX_MESSAGE:
            text = f"Keep questions under {orchestrator.MAX_MESSAGE} characters."
            return Response({"message": [text]}, status=400)
        user = request.user
        s = control.get_settings(user.org)
        consent = control.consent_state(user)
        if s.enabled and control.provider_configured() and not consent["accepted"]:
            return Response({"consent_required": True, "consent": consent}, status=428)
        if "text/event-stream" not in request.headers.get("Accept", ""):
            return Response(orchestrator.run(user, message, request))

        def events():
            for event in orchestrator.turn(user, message, request):
                yield f"data: {json.dumps(event, default=str)}\n\n"

        response = StreamingHttpResponse(events(), content_type="text/event-stream")
        response["Cache-Control"] = "no-store"
        response["X-Accel-Buffering"] = "no"
        return response


class ConsentView(PolicyAPIView):
    policy_action = "ai.consent"

    def get(self, request):
        return Response(control.consent_state(request.user))

    def post(self, request):
        control.give_consent(request.user, request)
        return Response(control.consent_state(request.user), status=201)

    def delete(self, request):
        control.withdraw_consent(request.user, request)
        orchestrator.clear_memory(request.user)
        return Response(control.consent_state(request.user))


class MemoryView(PolicyAPIView):
    policy_action = "ai.memory"

    def delete(self, request):
        orchestrator.clear_memory(request.user)
        audit(request, "ai.memory_cleared")
        return Response(status=204)


class ProposalListView(PolicyAPIView):
    policy_action = "ai.proposals"

    def get(self, request):
        rows = AIProposal.objects.for_org(request.user.org).filter(
            user=request.user, status=ProposalStatus.PENDING, expires_at__gt=timezone.now()
        )
        return Response({"results": [tools.proposal_dict(p) for p in rows[:20]]})


class ProposalDecisionView(PolicyAPIView):
    policy_action = "ai.proposals"
    decide = None

    def post(self, request, pk):
        result = self.decide(request.user, pk, request)
        if result is None:
            raise Http404
        return Response(result)


class ProposalConfirmView(ProposalDecisionView):
    decide = staticmethod(tools.confirm)


class ProposalCancelView(ProposalDecisionView):
    decide = staticmethod(tools.cancel)


class SettingsView(PolicyAPIView):
    policy_action = "ai.settings"

    def get(self, request):
        return Response(control.settings_dict(control.get_settings(request.user.org)))

    def put(self, request):
        deny_demo(request.user, "change the assistant's settings")
        if not isinstance(request.data, dict):
            return Response({"detail": "Send the settings as an object."}, status=400)
        s = control.update_settings(request.user.org, dict(request.data), request.user, request)
        return Response(control.settings_dict(s))


class UsageView(PolicyAPIView):
    """Counts and estimated spending. No questions, no personal data."""

    policy_action = "ai.usage"

    def get(self, request):
        org = request.user.org
        calls = AICall.objects.for_org(org).filter(created_at__gte=timezone.now() - timedelta(days=30))
        tokens = calls.aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"))
        recent = [
            {
                "id": str(c.id),
                "at": c.created_at.isoformat(),
                "role": c.role,
                "agent": c.agent,
                "outcome": c.outcome,
                "tools": c.tools,
                "latency_ms": c.latency_ms,
            }
            for c in calls[:20]
        ]
        return Response(
            {
                "days": 30,
                "turns": calls.count(),
                "by_outcome": dict(calls.order_by().values_list("outcome").annotate(n=Count("id"))),
                "input_tokens": tokens["i"] or 0,
                "output_tokens": tokens["o"] or 0,
                "month_spend": str(control.month_spend(org)),
                "breaker_open": control.breaker_open(),
                "recent": recent,
            }
        )
