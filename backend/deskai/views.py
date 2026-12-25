"""Desk AI endpoints. Each names its policy action; records are found through the modules' own visible_*
queries, so another organisation's, or another team's, answer 404."""

from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from core.policy import in_scope
from core.views import PolicyAPIView

from . import actions, assist, coaching, config, feedback, insights, qa, triage
from .models import QAReview, Triage, TriageStatus


def _uuid(value) -> str:
    return str(serializers.UUIDField().run_validation(str(value or "")))


def _off(org, feature):
    if not config.feature_on(org, feature):
        raise Http404  # a switched-off feature looks like no feature at all


def get_conversation(request, pk):
    from inbox.services import visible_conversations

    row = visible_conversations(request.user).select_related("contact__company", "team").filter(pk=pk).first()
    if row is None:
        raise Http404
    return row


def get_call(request, pk):
    from calls.views import visible_calls

    row = visible_calls(request.user).filter(pk=pk).first()
    if row is None:
        raise Http404
    return row


# ---------------------------------------------------------------- assist
class ConversationAssistView(PolicyAPIView):
    """?tone=friendly|formal|short"""

    policy_action = "deskai.assist"

    def get(self, request, pk):
        _off(request.user.org, "assist")
        conversation = get_conversation(request, pk)
        return Response(
            assist.conversation_assist(
                request.user, conversation, request.query_params.get("tone", "friendly")
            )
        )


class CallAssistView(PolicyAPIView):
    policy_action = "deskai.assist"

    def get(self, request, pk):
        _off(request.user.org, "assist")
        return Response(assist.call_assist(request.user, get_call(request, pk)))


class CardListView(PolicyAPIView):
    """POST {"kind", "conversation"}: prepare the card of one suggested action. Nothing happens yet."""

    policy_action = "deskai.cards"

    def post(self, request):
        kind = str(request.data.get("kind", ""))
        conversation = get_conversation(request, _uuid(request.data.get("conversation")))
        return Response(assist_card(request, kind, conversation), status=201)


def assist_card(request, kind, conversation):
    from .actions import create_card

    return create_card(request.user, kind, conversation, request)


class CardDecisionView(PolicyAPIView):
    """The person's own card: confirm runs it (permissions checked again), cancel drops it."""

    policy_action = "deskai.cards"
    decide = None

    def post(self, request, pk):
        from ai.models import AIProposal

        own = AIProposal.objects.for_org(request.user.org).filter(
            pk=pk, user=request.user, tool__startswith="desk_"
        )
        own = own | AIProposal.objects.for_org(request.user.org).filter(
            pk=pk, user=request.user, tool="kb_create_draft"
        )
        if not own.exists():
            raise Http404
        result = self.decide(request.user, pk, request)
        if result is None:
            raise Http404
        return Response(result)


class CardConfirmView(CardDecisionView):
    decide = staticmethod(actions.confirm)


class CardCancelView(CardDecisionView):
    decide = staticmethod(actions.cancel)


class FeedbackView(PolicyAPIView):
    """POST {"suggestion": id, "accepted": bool}: what the person did with a suggestion."""

    policy_action = "deskai.feedback"

    def post(self, request):
        accepted = request.data.get("accepted")
        if not isinstance(accepted, bool):
            return Response({"accepted": ["Use true or false."]}, status=400)
        row = feedback.decide(request.user, _uuid(request.data.get("suggestion")), accepted)
        if row is None:
            raise Http404
        return Response({"id": str(row.pk), "status": row.status})


# ---------------------------------------------------------------- triage
class TriageQueueView(PolicyAPIView):
    """Open conversations whose suggestion waits for a person. ?all=1 also those above the queue level."""

    policy_action = "triage.read"

    def get(self, request):
        from inbox.services import visible_conversations

        _off(request.user.org, "triage")
        s = config.get_settings(request.user.org)
        visible = (
            visible_conversations(request.user).filter(merged_into=None).exclude(status="closed").values("pk")
        )
        rows = (
            Triage.objects.for_org(request.user.org)
            .filter(status=TriageStatus.PENDING, conversation__in=visible)
            .select_related("conversation__contact", "conversation__team", "team", "duplicate")
        )
        everything = request.query_params.get("all") == "1"
        if not everything:
            rows = rows.filter(overall__lt=s.queue_below)
        rows = list(rows.order_by("overall", "-created_at")[:100])
        return Response(
            {
                "results": [triage.triage_dict(t, t.conversation, s) for t in rows],
                "queue_below": s.queue_below,
                "preselect_at": s.preselect_at,
                "auto_apply": s.auto_apply,
            }
        )


class TriageView(PolicyAPIView):
    """GET: the suggestion (made now if there is none). POST {"accept": {...}} or {"dismiss": true}."""

    policy_actions = {"GET": "triage.read", "POST": "triage.decide"}

    def get(self, request, pk):
        _off(request.user.org, "triage")
        conversation = get_conversation(request, pk)
        row = (
            Triage.objects.for_org(conversation.org)
            .select_related("team", "duplicate")
            .filter(conversation=conversation)
            .first()
        )
        if row is None:
            row = triage.run(conversation, request.user)
        return Response(
            {"triage": triage.triage_dict(row, conversation, config.get_settings(conversation.org))}
        )

    def post(self, request, pk):
        _off(request.user.org, "triage")
        conversation = get_conversation(request, pk)
        accept = None if request.data.get("dismiss") is True else request.data.get("accept")
        if accept is None and request.data.get("dismiss") is not True:
            return Response({"accept": ["Choose what to accept, or dismiss it."]}, status=400)
        row = triage.decide(request.user, conversation, accept, request)
        conversation.refresh_from_db()
        return Response(
            {"triage": triage.triage_dict(row, conversation, config.get_settings(conversation.org))}
        )


# ---------------------------------------------------------------- QA
def get_review(request, pk) -> QAReview:
    row = qa.visible_reviews(request.user).filter(pk=pk).first()
    if row is None:
        raise Http404
    return row


class ReviewListView(PolicyAPIView):
    """GET: reviews this person may see (supervisors: all; agents: their own final ones).
    POST {"call": id} or {"conversation": id}: pre-score it."""

    policy_actions = {"GET": "qa.read", "POST": "qa.review"}

    def get(self, request):
        _off(request.user.org, "qa")
        rows = qa.visible_reviews(request.user)
        status = request.query_params.get("status")
        if status in ("draft", "final"):
            rows = rows.filter(status=status)
        if request.query_params.get("agent") and in_scope(request.user, "qa.all"):
            rows = rows.filter(agent_id=_uuid(request.query_params["agent"]))
        out = []
        for r in rows[:100]:
            row = qa.review_dict(r)
            row.pop("lines")
            out.append(row)
        return Response({"results": out, "all": in_scope(request.user, "qa.all")})

    def post(self, request):
        from inbox.services import visible_conversations

        _off(request.user.org, "qa")
        if request.data.get("call"):
            target = get_call(request, _uuid(request.data["call"]))
        else:
            pk = _uuid(request.data.get("conversation"))
            target = visible_conversations(request.user).filter(pk=pk).first()
            if target is None:
                raise Http404
        row = qa.prescore(request.user, target, request, again=request.data.get("again") is True)
        return Response(qa.review_dict(row), status=201)


class ReviewView(PolicyAPIView):
    """PATCH {"scores": {key: 0..2}, "feedback": str, "finalise": bool}: only drafts change."""

    policy_actions = {"GET": "qa.read", "PATCH": "qa.review"}

    def get(self, request, pk):
        _off(request.user.org, "qa")
        return Response(qa.review_dict(get_review(request, pk)))

    def patch(self, request, pk):
        _off(request.user.org, "qa")
        row = qa.review(request.user, get_review(request, pk), dict(request.data), request)
        return Response(qa.review_dict(row))


class QACandidatesView(PolicyAPIView):
    policy_action = "qa.review"

    def get(self, request):
        _off(request.user.org, "qa")
        return Response({"results": qa.candidates(request.user.org)})


class QADashboardView(PolicyAPIView):
    policy_action = "qa.review"

    def get(self, request):
        _off(request.user.org, "qa")
        return Response(qa.dashboard(request.user.org))


class ScorecardView(PolicyAPIView):
    policy_actions = {"GET": "qa.scorecard", "PUT": "qa.scorecard"}

    def get(self, request):
        return Response({"items": qa.scorecard(request.user.org)})

    def put(self, request):
        return Response({"items": qa.save_scorecard(request.user, request.data.get("items"), request)})


# ---------------------------------------------------------------- sales coaching
class CoachingView(PolicyAPIView):
    """What was found in a sales call to a lead this person may open."""

    policy_action = "coaching.read"

    def get(self, request, pk):
        from sales.models import Attempt
        from sales.services import visible_leads

        _off(request.user.org, "coaching")
        # The calls of a lead this person may open, as on the lead's page.
        rows = Attempt.objects.for_org(request.user.org).select_related("call", "lead", "rep")
        rows = rows.filter(lead__in=visible_leads(request.user).values("pk"))
        attempt = rows.filter(pk=pk).first()
        if attempt is None:
            raise Http404
        row = getattr(attempt, "coaching", None) if hasattr(attempt, "coaching") else None
        if row is None and attempt.outcome:
            row = coaching.analyse(attempt, request.user)
        return Response(
            {
                "coaching": coaching.coaching_dict(row),
                "lead": {"score": attempt.lead.score, "reasons": attempt.lead.score_reasons},
            }
        )


class PlaybookView(PolicyAPIView):
    policy_actions = {"GET": "coaching.read", "PUT": "coaching.playbook"}

    def get(self, request):
        return Response({"items": [playbook_dict(o) for o in coaching.playbook(request.user.org)]})

    def put(self, request):
        rows = coaching.save_playbook(request.user, request.data.get("items"), request)
        return Response({"items": [playbook_dict(o) for o in rows]})


def playbook_dict(o) -> dict:
    return {"key": o.key, "label": o.label, "keywords": o.keywords, "response": o.response}


# ---------------------------------------------------------------- insights and settings
class InsightsView(PolicyAPIView):
    policy_action = "insights.read"

    def get(self, request):
        _off(request.user.org, "insights")
        return Response({**insights.overview(request.user.org), "at": timezone.now().isoformat()})


class SettingsView(PolicyAPIView):
    policy_action = "deskai.settings"

    def get(self, request):
        return Response(config.settings_dict(config.get_settings(request.user.org)))

    def put(self, request):
        if not isinstance(request.data, dict):
            return Response({"detail": "Send the settings as an object."}, status=400)
        s = config.update_settings(request.user.org, dict(request.data), request.user, request)
        return Response(config.settings_dict(s))
