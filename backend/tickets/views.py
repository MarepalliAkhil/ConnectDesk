from zoneinfo import available_timezones

from django.db import transaction
from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response

from contacts.views import get_contact
from core.audit import audit
from core.utils import paginate
from core.views import PolicyAPIView
from demo.access import deny_demo
from inbox import services as inbox
from inbox.models import Priority
from inbox.public import PublicView
from inbox.views import (
    TextSerializer,
    conversation_detail,
    filter_people,
    get_conversation,
    message_dict,
)
from teams import services as teams
from teams.calendar import check_hours
from teams.models import Holiday

from . import home, services, sla
from .models import DONE, SlaPolicy, Status, Survey, Ticket, TicketType


class TicketSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=200, required=False)
    status = serializers.ChoiceField(Status.choices, required=False)
    priority = serializers.ChoiceField(Priority.choices, required=False)
    type = serializers.ChoiceField(TicketType.choices, required=False)
    team = serializers.UUIDField(required=False)
    assignee = serializers.UUIDField(required=False, allow_null=True)


class NewTicketSerializer(TicketSerializer):
    """Of an existing conversation, or for a contact with a subject of its own."""

    status = None
    conversation = serializers.UUIDField(required=False)
    contact = serializers.UUIDField(required=False)
    message = serializers.CharField(max_length=10_000, required=False, allow_blank=True)

    def validate(self, attrs):
        if not attrs.get("conversation"):
            if not attrs.get("contact"):
                raise serializers.ValidationError({"contact": "Choose the customer."})
            if not attrs.get("subject"):
                raise serializers.ValidationError({"subject": "Say in a few words what it is about."})
        return attrs


class MergeSerializer(serializers.Serializer):
    other = serializers.UUIDField()


def ticket_dict(t: Ticket, desk: sla.Desk) -> dict:
    return {
        "id": str(t.pk),
        "number": t.code,
        "subject": t.subject,
        "status": t.status,
        "status_label": t.get_status_display(),
        "priority": t.priority,
        "type": t.type,
        "team": {"id": str(t.team_id), "name": t.team.name},
        "assignee": {"id": str(t.assignee_id), "name": t.assignee.full_name} if t.assignee else None,
        "contact": {"id": str(t.contact_id), "name": t.contact.name},
        "channel": t.conversation.channel,
        "merged_into": {"id": str(t.merged_into_id), "number": t.merged_into.code} if t.merged_into else None,
        "created_at": t.created_at.isoformat(),
        "sla": sla.clock(t, desk),
    }


def ticket_detail(t: Ticket) -> dict:
    survey = Survey.objects.for_org(t.org).filter(ticket=t).exclude(answered_at=None).first()
    others = Ticket.objects.for_org(t.org).filter(contact=t.contact, merged_into=None).exclude(pk=t.pk)
    return {
        **ticket_dict(t, sla.desk_for(t.org)),
        "conversation": conversation_detail(t.conversation),
        "survey": {"rating": survey.rating, "comment": survey.comment} if survey else None,
        "_others": others,
    }


def get_ticket(request, pk) -> Ticket:
    ticket = services.visible_tickets(request.user).filter(pk=pk).first()
    if ticket is None:
        raise Http404
    return ticket


def answer(request, ticket: Ticket, status: int = 200) -> Response:
    """The ticket as it is now, with the same customer's other tickets that this person may see."""
    fresh = Ticket.objects.for_org(ticket.org).select_related(
        "contact__company", "team", "assignee", "conversation", "merged_into", "org"
    )
    data = ticket_detail(fresh.get(pk=ticket.pk))
    others = teams.only_visible(request.user, data.pop("_others"))[:10]
    data["other_tickets"] = [
        {"id": str(t.pk), "number": t.code, "subject": t.subject, "status_label": t.get_status_display()}
        for t in others
    ]
    return Response(data, status=status)


class TicketListView(PolicyAPIView):
    """?view=mine|unassigned|breaching|breached|open &status &priority &type &team &assignee &q"""

    policy_actions = {"GET": "tickets.read", "POST": "tickets.create"}

    def get(self, request):
        user, params = request.user, request.query_params
        teams.seen(user)
        rows = filter_people(services.visible_tickets(user), user, params)
        view = params.get("view", "")
        if view in ("mine", "unassigned", "open"):
            rows = rows.exclude(status__in=DONE)
        if view == "mine":
            rows = rows.filter(assignee=user)
        elif view == "unassigned":
            rows = rows.filter(assignee=None)
        elif view == "breaching":
            rows = rows.filter(sla.breaching_soon())
        elif view == "breached":
            rows = rows.filter(sla.breached())
        for name in ("status", "type"):
            if value := params.get(name):
                rows = rows.filter(**{name: value})
        if q := params.get("q", "").strip():
            found = inbox.searching(user, inbox.visible_conversations(user), q)
            rows = rows.filter(conversation__in=found.order_by().values("pk"))
        desk = sla.desk_for(user.org)
        return paginate(self, request, rows, lambda t: ticket_dict(t, desk))

    def post(self, request):
        data = NewTicketSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        conversation, contact = values.pop("conversation", None), values.pop("contact", None)
        if conversation:
            source = get_conversation(request, conversation)
            ticket = services.open_ticket(request.user, source, values, request)
        else:
            ticket = services.create_ticket(request.user, get_contact(request, contact), values, request)
        return answer(request, ticket, 201)


class TicketView(PolicyAPIView):
    policy_actions = {"GET": "tickets.read", "PATCH": "tickets.update"}

    def get(self, request, pk):
        return answer(request, get_ticket(request, pk))

    def patch(self, request, pk):
        ticket = get_ticket(request, pk)
        data = TicketSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return answer(request, services.update_ticket(request.user, ticket, data.validated_data, request))


class TicketReplyView(PolicyAPIView):
    policy_action = "tickets.reply"

    def post(self, request, pk):
        ticket = get_ticket(request, pk)
        data = TextSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        message = inbox.reply(request.user, ticket.conversation, data.validated_data["body"], request)
        return Response(message_dict(message), status=201)


class TicketNoteView(PolicyAPIView):
    policy_action = "tickets.note"

    def post(self, request, pk):
        ticket = get_ticket(request, pk)
        data = TextSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        message = inbox.add_note(request.user, ticket.conversation, data.validated_data["body"], request)
        return Response(message_dict(message), status=201)


class TicketMergeView(PolicyAPIView):
    """POST {"other": id}: the ticket in the address stays, the other one is closed into it."""

    policy_action = "tickets.merge"

    def post(self, request, pk):
        ticket = get_ticket(request, pk)
        data = MergeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        other = get_ticket(request, data.validated_data["other"])
        return answer(request, services.merge_tickets(request.user, ticket, other, request))


class HomeView(PolicyAPIView):
    policy_action = "desk.home"

    def get(self, request):
        teams.seen(request.user)
        return Response(home.home_for(request.user))


# ---------------------------------------------------------------- settings
class TargetSerializer(serializers.Serializer):
    first_response_minutes = serializers.IntegerField(min_value=1, max_value=60 * 24 * 60)
    resolution_minutes = serializers.IntegerField(min_value=1, max_value=60 * 24 * 60)

    def validate(self, attrs):
        if attrs["resolution_minutes"] < attrs["first_response_minutes"]:
            raise serializers.ValidationError(
                {"resolution_minutes": "The solution cannot be due before the first answer."}
            )
        return attrs


class HolidaySerializer(serializers.Serializer):
    date = serializers.DateField()
    name = serializers.CharField(max_length=80)


class SettingsSerializer(serializers.Serializer):
    time_zone = serializers.CharField(max_length=64, required=False)
    hours = serializers.JSONField(required=False)
    holidays = HolidaySerializer(many=True, required=False, max_length=100)
    greeting = serializers.CharField(max_length=200, required=False)
    default_team = serializers.UUIDField(required=False)
    targets = serializers.DictField(child=TargetSerializer(), required=False)

    def validate_time_zone(self, value):
        if value not in available_timezones():
            raise serializers.ValidationError("Choose a time zone from the list, for example Asia/Kolkata.")
        return value

    def validate_hours(self, value):
        try:
            return check_hours(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from None

    def validate_holidays(self, value):
        if len({h["date"] for h in value}) != len(value):
            raise serializers.ValidationError("Two holidays have the same date.")
        return value

    def validate_targets(self, value):
        if set(value) - set(Priority.values):
            raise serializers.ValidationError("Unknown priority.")
        return value


def settings_dict(org) -> dict:
    row = teams.desk_settings(org)
    return {
        "public_key": row.public_key,
        "time_zone": row.time_zone,
        "hours": row.hours,
        "holidays": [{"date": h.date.isoformat(), "name": h.name} for h in Holiday.objects.for_org(org)],
        "greeting": row.greeting,
        "default_team": str(row.default_team_id) if row.default_team_id else None,
        "targets": {
            priority: {"first_response_minutes": first, "resolution_minutes": solve}
            for priority, (first, solve) in sla.policies(org).items()
        },
    }


class SettingsView(PolicyAPIView):
    policy_actions = {"GET": "desk.settings_read", "PUT": "desk.settings_update"}

    def get(self, request):
        return Response(settings_dict(request.user.org))

    @transaction.atomic
    def put(self, request):
        deny_demo(request.user, "change the desk settings")
        data = SettingsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values, org = data.validated_data, request.user.org
        row = teams.desk_settings(org)
        for name in ("time_zone", "hours", "greeting"):
            if name in values:
                setattr(row, name, values[name])
        if "default_team" in values:
            row.default_team = teams.get_team(org, values["default_team"])
        row.save(update_fields=["time_zone", "hours", "greeting", "default_team"])
        if "holidays" in values:
            Holiday.objects.for_org(org).delete()
            Holiday.objects.for_org(org).bulk_create([Holiday(**h) for h in values["holidays"]])
        for priority, target in values.get("targets", {}).items():
            SlaPolicy.objects.for_org(org).update_or_create(priority=priority, defaults=target)
        if {"time_zone", "hours", "holidays", "targets"} & set(values):
            sla.refresh_open_tickets(org)
        audit(request, "desk.settings_updated", org=org, fields=sorted(values))
        return Response(settings_dict(org))


# ---------------------------------------------------------------- the survey page
class AnswerSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=2000, required=False, allow_blank=True)


class SurveyView(PublicView):
    policy_action = "public.survey"
    throttle_scope = "public_survey"

    def get(self, request):
        survey, state = services.find_survey(request.query_params.get("token", ""))
        if survey is None:
            return Response({"status": state})
        return Response({"status": state, "business": survey.org.name, "ticket": survey.ticket.code})

    def post(self, request):
        data = AnswerSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        state = services.answer_survey(values["token"], values["rating"], values.get("comment", ""))
        if state != "ok":
            return Response({"detail": "This link no longer works.", "status": state}, status=410)
        return Response({"detail": "Thank you for telling us."})
