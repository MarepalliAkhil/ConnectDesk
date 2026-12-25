from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.serializers import PHONE_RE
from contacts.services import TagsField
from contacts.views import contact_dict, get_contact
from core.audit import audit
from core.masking import phone_for
from core.utils import paginate
from core.views import PolicyAPIView
from teams import services as teams

from . import canned, services
from .models import (
    CallDirection,
    CallLog,
    CallOutcome,
    CannedResponse,
    Conversation,
    ConversationStatus,
    Message,
    Priority,
)


class TextSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=10_000)


class ConversationSerializer(serializers.Serializer):
    status = serializers.ChoiceField(ConversationStatus.choices, required=False)
    priority = serializers.ChoiceField(Priority.choices, required=False)
    team = serializers.UUIDField(required=False)
    assignee = serializers.UUIDField(required=False, allow_null=True)
    tags = TagsField(required=False)
    unread = serializers.BooleanField(required=False)


class EmailSerializer(serializers.Serializer):
    from_email = serializers.EmailField(max_length=254)
    from_name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    subject = serializers.CharField(max_length=300, required=False, allow_blank=True)
    body = serializers.CharField(max_length=20_000)


class CallSerializer(serializers.Serializer):
    contact = serializers.UUIDField()
    direction = serializers.ChoiceField(CallDirection.choices)
    number = serializers.RegexField(PHONE_RE, required=False, allow_blank=True)
    duration_seconds = serializers.IntegerField(min_value=0, max_value=24 * 3600, required=False)
    outcome = serializers.ChoiceField(CallOutcome.choices)
    notes = serializers.CharField(max_length=5000, required=False, allow_blank=True)


class CannedSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=80)
    body = serializers.CharField(max_length=5000)

    def validate_body(self, value):
        if unknown := canned.unknown_placeholders(value):
            raise serializers.ValidationError(
                f"Unknown placeholder: {', '.join(unknown)}. Use {', '.join(canned.VALUES)}."
            )
        return value


def message_dict(m: Message) -> dict:
    return {
        "id": str(m.pk),
        "kind": m.kind,
        "author": m.author.full_name if m.author else None,
        "body": m.body,
        "created_at": m.created_at.isoformat(),
    }


def call_dict(c: CallLog, viewer) -> dict:
    return {
        "id": str(c.pk),
        "direction": c.direction,
        "number": phone_for(viewer, c.number),
        "duration_seconds": c.duration_seconds,
        "outcome": c.outcome,
        "outcome_label": c.get_outcome_display(),
        "notes": c.notes,
        "agent": c.agent.full_name if c.agent else None,
        "started_at": c.started_at.isoformat(),
    }


def conversation_dict(c: Conversation, desk=None) -> dict:
    """`desk` (tickets.sla.Desk) adds the ticket's clock."""
    ticket = services.ticket_of(c)
    out = {
        "id": str(c.pk),
        "channel": c.channel,
        "subject": c.subject,
        "status": c.status,
        "priority": c.priority,
        "team": {"id": str(c.team_id), "name": c.team.name},
        "assignee": {"id": str(c.assignee_id), "name": c.assignee.full_name} if c.assignee else None,
        "contact": {"id": str(c.contact_id), "name": c.contact.name},
        "tags": c.tags,
        "category": c.category,
        "unread": c.unread,
        "preview": c.preview,
        "merged_into": str(c.merged_into_id) if c.merged_into_id else None,
        "last_message_at": c.last_message_at.isoformat(),
        "ticket": None,
    }
    if ticket:
        from tickets import sla

        out["ticket"] = {
            "id": str(ticket.pk),
            "number": ticket.code,
            "status": ticket.status,
            "sla": sla.clock(ticket, desk) if desk else None,
        }
    return out


def conversation_detail(c: Conversation, viewer) -> dict:
    from tickets import sla

    return {
        **conversation_dict(c, sla.desk_for(c.org)),
        "contact": contact_dict(c.contact, viewer),
        "messages": [message_dict(m) for m in c.messages.select_related("author")],
        "calls": [call_dict(call, viewer) for call in c.calls.select_related("agent")],
    }


def get_conversation(request, pk) -> Conversation:
    """404 for another organisation's, and for one of a team this person does not see."""
    conversation = services.visible_conversations(request.user).filter(pk=pk).first()
    if conversation is None:
        raise Http404
    return conversation


# ---------------------------------------------------------------- filters shared with the ticket list
def uuid_or_400(value: str):
    return serializers.UUIDField().run_validation(value)


def filter_people(rows, user, params):
    """team=<id>, assignee=<id>|me|none and priority=<key>, for conversations and tickets."""
    if team := params.get("team"):
        rows = rows.filter(team=uuid_or_400(team))
    if priority := params.get("priority"):
        rows = rows.filter(priority=priority)
    match params.get("assignee"):
        case None | "":
            return rows
        case "me":
            return rows.filter(assignee=user)
        case "none":
            return rows.filter(assignee=None)
        case other:
            return rows.filter(assignee=uuid_or_400(other))


def apply_view(rows, name: str, user):
    """The saved views of the inbox."""
    from tickets import sla

    active = rows.exclude(status=ConversationStatus.CLOSED)
    if name == "mine":
        return active.filter(assignee=user)
    if name == "unassigned":
        return active.filter(assignee=None)
    if name == "breaching":
        return active.filter(sla.breaching_soon(prefix="ticket__"))
    return rows


class ConversationListView(PolicyAPIView):
    """?view=mine|unassigned|breaching &channel &status &assignee &team &tag &priority &unread=1 &q"""

    policy_action = "inbox.read"

    def get(self, request):
        from tickets import sla

        user, params = request.user, request.query_params
        teams.seen(user)
        everything = services.visible_conversations(user).filter(merged_into=None)
        rows = filter_people(apply_view(everything, params.get("view", ""), user), user, params)
        for name in ("channel", "status"):
            if value := params.get(name):
                rows = rows.filter(**{name: value})
        if tag := params.get("tag", "").strip().lower():
            rows = rows.filter(tags__contains=[tag])
        if params.get("unread") == "1":
            rows = rows.filter(unread=True)
        if q := params.get("q", "").strip():
            rows = services.searching(user, rows, q)
        desk = sla.desk_for(user.org)
        response = paginate(self, request, rows, lambda c: conversation_dict(c, desk))
        response.data["views"] = {
            name: apply_view(everything, name, user).count() for name in ("mine", "unassigned", "breaching")
        }
        return response


class ConversationView(PolicyAPIView):
    policy_actions = {"GET": "inbox.read", "PATCH": "inbox.update"}

    def get(self, request, pk):
        return Response(conversation_detail(get_conversation(request, pk), request.user))

    def patch(self, request, pk):
        conversation = get_conversation(request, pk)
        data = ConversationSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        changed = services.update_conversation(request.user, conversation, data.validated_data, request)
        # Whoever hands a conversation to another team may no longer open it; they still get this answer.
        rows = Conversation.objects.for_org(request.user.org).select_related("contact__company", "team")
        return Response(conversation_detail(rows.get(pk=changed.pk), request.user))


class ReplyView(PolicyAPIView):
    policy_action = "inbox.reply"

    def post(self, request, pk):
        conversation = get_conversation(request, pk)
        data = TextSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        message = services.reply(request.user, conversation, data.validated_data["body"], request)
        return Response(message_dict(message), status=201)


class NoteView(PolicyAPIView):
    policy_action = "inbox.note"

    def post(self, request, pk):
        conversation = get_conversation(request, pk)
        data = TextSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        message = services.add_note(request.user, conversation, data.validated_data["body"], request)
        return Response(message_dict(message), status=201)


class ReceiveEmailView(PolicyAPIView):
    """Stands in for a mail server: the same body an inbound email adapter would hand over."""

    policy_action = "inbox.receive_email"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "receive_email"

    def post(self, request):
        data = EmailSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        conversation, created = services.receive_email(request.user.org, **data.validated_data)
        return Response({"conversation": str(conversation.pk), "created": created}, status=201)


class CallListView(PolicyAPIView):
    policy_actions = {"POST": "calls.log"}

    def post(self, request):
        data = CallSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        contact = get_contact(request, values.pop("contact"))
        call = services.log_call(request.user, contact, values, request)
        return Response(
            {**call_dict(call, request.user), "conversation": str(call.conversation_id)}, status=201
        )


# ---------------------------------------------------------------- canned responses
def canned_dict(row: CannedResponse) -> dict:
    return {"id": str(row.pk), "title": row.title, "body": row.body}


def get_canned(request, pk) -> CannedResponse:
    row = CannedResponse.objects.for_org(request.user.org).filter(pk=pk).first()
    if row is None:
        raise Http404
    return row


def save_canned(request, row: CannedResponse, data) -> CannedResponse:
    data.is_valid(raise_exception=True)
    values = data.validated_data
    same = CannedResponse.objects.for_org(row.org).filter(title=values.get("title", row.title))
    if same.exclude(pk=row.pk).exists():
        raise serializers.ValidationError({"title": "You already have a response with this title."})
    for name, value in values.items():
        setattr(row, name, value)
    row.save()
    audit(request, "canned.saved", target=row)
    return row


class CannedListView(PolicyAPIView):
    policy_actions = {"GET": "canned.read", "POST": "canned.manage"}

    def get(self, request):
        rows = CannedResponse.objects.for_org(request.user.org)[:200]
        return Response({"results": [canned_dict(r) for r in rows], "placeholders": list(canned.VALUES)})

    def post(self, request):
        row = CannedResponse(org=request.user.org)
        return Response(
            canned_dict(save_canned(request, row, CannedSerializer(data=request.data))), status=201
        )


class CannedView(PolicyAPIView):
    """GET ?conversation=<id>: the text filled in for that conversation, ready to check and send."""

    policy_actions = {"GET": "canned.read", "PATCH": "canned.manage", "DELETE": "canned.manage"}

    def get(self, request, pk):
        row = get_canned(request, pk)
        conversation = get_conversation(request, uuid_or_400(request.query_params.get("conversation", "")))
        text, empty = canned.fill(row.body, conversation, request.user)
        return Response({"text": text, "empty": empty})

    def patch(self, request, pk):
        row = get_canned(request, pk)
        return Response(
            canned_dict(save_canned(request, row, CannedSerializer(data=request.data, partial=True)))
        )

    def delete(self, request, pk):
        row = get_canned(request, pk)
        audit(request, "canned.deleted", target=row)
        row.delete()
        return Response(status=204)
