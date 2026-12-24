import re
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from accounts.serializers import PHONE_RE
from contacts.services import contacts
from core.audit import audit
from core.masking import mask_phone, phone_for, sees_numbers
from core.utils import paginate
from core.views import PolicyAPIView
from teams import services as teams
from teams.calendar import calendar_for

from . import engine, ivr, wallboard
from .csvfile import find_column, read_csv
from .models import (
    LIVE,
    AfterHours,
    AgentState,
    AgentStateLog,
    Call,
    Callback,
    CallQueue,
    CallSettings,
    CallStatus,
    Direction,
    Disposition,
    DoNotCall,
    State,
)
from .records import wrap_up

RECENT = timedelta(hours=1)
LINKS = ("contact__company", "team", "agent", "consult", "log", "attempt")


def visible_calls(user):
    """Everybody's for those who see every team; else the calls of one's teams and one's own."""
    rows = Call.objects.for_org(user.org).select_related(*LINKS)
    if teams.sees_all_teams(user):
        return rows
    mine = teams.teams(user.org).filter(members__user=user).values("pk")
    return rows.filter(Q(team__in=mine) | Q(agent=user) | Q(consult=user))


def seconds_since(moment, now) -> int | None:
    return max(0, int((now - moment).total_seconds())) if moment else None


def call_dict(c: Call, viewer, now=None) -> dict:
    now = now or timezone.now()
    return {
        "id": str(c.pk),
        "direction": c.direction,
        "status": c.status,
        "result": c.result,
        "result_label": c.get_result_display() if c.result else "",
        "simulated": c.provider == "simulated",
        "number": phone_for(viewer, c.number),
        "number_masked": not sees_numbers(viewer),
        "name": c.contact.name if c.contact else c.caller_name,
        "contact": {"id": str(c.contact_id), "name": c.contact.name} if c.contact else None,
        "team": {"id": str(c.team_id), "name": c.team.name} if c.team else None,
        "agent": {"id": str(c.agent_id), "name": c.agent.full_name} if c.agent else None,
        "ivr_path": c.ivr_path,
        "created_at": c.created_at.isoformat(),
        "talk_seconds": seconds_since(c.answered_at, now) if c.status in LIVE else c.talk_seconds,
        "wait_seconds": seconds_since(c.entered_at, c.answered_at or c.ended_at or now),
        "muted": c.muted,
        "on_hold": c.held_since is not None,
        "consult": (
            {"id": str(c.consult_id), "name": c.consult.full_name, "joined": c.consult_joined}
            if c.consult
            else None
        ),
        "transfers": c.transfers,
        "disposition": c.disposition,
        "disposition_label": c.get_disposition_display() if c.disposition else "",
        "notes": c.notes,
        "wrapped_up": c.wrapped_up_at is not None,
        "conversation": str(c.log.conversation_id) if c.log else None,
        # A sales call is finished with an outcome (sales/views.py), not with a disposition.
        "attempt": str(c.attempt.pk) if hasattr(c, "attempt") else None,
    }


def call_detail(c: Call, viewer) -> dict:
    """With the card of the contact and the invented transcript."""
    card = None
    if c.contact:
        card = {
            "id": str(c.contact_id),
            "name": c.contact.name,
            "company": c.contact.company.name if c.contact.company else "",
            "language": c.contact.language,
            "tags": c.contact.tags,
            "notes": c.contact.notes,
        }
    return {**call_dict(c, viewer), "card": card, "sample_transcript": c.transcript}


# ---------------------------------------------------------------- my phone
def phone_of(user) -> dict:
    """My state, the call I have, and the one I still have to wrap up."""
    org, now = user.org, timezone.now()
    row = AgentState.objects.for_org(org).filter(user=user).first()
    mine = Call.objects.for_org(org).select_related(*LINKS)
    live = mine.filter(
        Q(agent=user, status__in=["ringing", "dialing", "active"]) | Q(consult=user, status="active")
    ).first()
    last = None
    if live is None:
        last = (
            mine.filter(agent=user, status=CallStatus.ENDED, wrapped_up_at=None).order_by("-ended_at").first()
        )
        # A call nobody took notes of is offered for an hour, not for ever.
        if last and (last.ended_at < now - RECENT or not (last.answered_at or last.direction == "outgoing")):
            last = None
    return {
        "state": row.state if row else State.OFFLINE,
        "seconds": seconds_since(row.since, now) if row else None,
        "wrap_up_left": max(0, int((row.wrap_until - now).total_seconds()))
        if row and row.wrap_until
        else None,
        "call": call_detail(live, user) if live else None,
        "consulted": bool(live and live.consult_id == user.pk),
        "to_wrap_up": call_detail(last, user) if last else None,
        "dispositions": [{"key": k, "label": v} for k, v in Disposition.choices],
    }


class MyPhoneView(PolicyAPIView):
    """The softphone asks every few seconds; that is also how the server knows somebody is there."""

    policy_action = "phone.use"

    def get(self, request):
        teams.seen(request.user)
        engine.catch_up(request.user.org)
        return Response(phone_of(request.user))


class StateSerializer(serializers.Serializer):
    state = serializers.ChoiceField([(s, s) for s in engine.CHOSEN])


class MyStateView(PolicyAPIView):
    policy_action = "phone.use"

    def put(self, request):
        data = StateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        teams.seen(request.user)
        with engine.open_engine(request.user.org) as e:
            e.choose_state(request.user, data.validated_data["state"])
        return Response(phone_of(request.user))


class DialSerializer(serializers.Serializer):
    number = serializers.RegexField(PHONE_RE, required=False)
    contact = serializers.UUIDField(required=False)
    callback = serializers.UUIDField(required=False)

    def validate(self, attrs):
        if len(attrs) != 1:
            raise serializers.ValidationError({"number": "Enter a number, or choose a contact."})
        return attrs


class DialView(PolicyAPIView):
    """Call a number, a contact or a callback. For the last two the number stays on the server."""

    policy_action = "phone.dial"

    def post(self, request):
        data = DialSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user, values = request.user, data.validated_data
        contact, team, number = None, None, values.get("number", "")
        if "contact" in values:
            contact = contacts(user.org).filter(pk=values["contact"]).first()
            if contact is None:
                raise Http404
            number = contact.phone
        if "callback" in values:
            row = get_callback(user, values["callback"])
            contact, team, number = row.contact, row.team, row.number
        with engine.open_engine(user.org) as e:
            if contact is not None and not number:
                engine.refuse("This contact has no phone number.")
            e.dial(user, number, contact=contact, team=team)
        return Response(phone_of(user), status=201)


class TransferSerializer(serializers.Serializer):
    kind = serializers.ChoiceField([("warm", "warm"), ("cold", "cold")])
    agent = serializers.UUIDField(required=False)
    team = serializers.UUIDField(required=False)

    def validate(self, attrs):
        if ("agent" in attrs) == ("team" in attrs):
            raise serializers.ValidationError({"agent": "Choose a person or a team."})
        return attrs


class OnSerializer(serializers.Serializer):
    on = serializers.BooleanField()


def get_call(user, pk) -> Call:
    call = visible_calls(user).filter(pk=pk).first()
    if call is None:
        raise Http404
    return call


class CallActionView(PolicyAPIView):
    """accept, decline, mute, hold, transfer, finish-transfer, cancel-transfer and end, for one's own call."""

    policy_action = "phone.use"

    def post(self, request, pk, action):
        user = request.user
        get_call(user, pk)
        if action in ("mute", "hold"):
            data = OnSerializer(data=request.data)
        elif action == "transfer":
            data = TransferSerializer(data=request.data)
        else:
            data = None
        values = {}
        if data is not None:
            data.is_valid(raise_exception=True)
            values = dict(data.validated_data)
        if values.get("team"):
            values["team"] = teams.get_team(user.org, values["team"])
        if values.get("agent"):
            person = teams.workers(user.org).filter(user=values["agent"]).select_related("user").first()
            if person is None:
                raise serializers.ValidationError({"agent": "Choose somebody of your organisation."})
            values["agent"] = person.user
        with engine.open_engine(user.org) as e:
            getattr(e, action.replace("-", "_"))(user, pk, **values)
        return Response(phone_of(user))


class WrapUpSerializer(serializers.Serializer):
    disposition = serializers.ChoiceField(Disposition.choices)
    notes = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    contact_name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    create_ticket = serializers.BooleanField(required=False)
    ticket_subject = serializers.CharField(max_length=200, required=False, allow_blank=True)


class WrapUpView(PolicyAPIView):
    policy_action = "phone.wrap_up"

    def post(self, request, pk):
        call = get_call(request.user, pk)
        if call.agent_id != request.user.pk or call.status != CallStatus.ENDED:
            engine.refuse("Only the person who had the call can finish it, after it ended.")
        data = WrapUpSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        call = wrap_up(request.user, call, data.validated_data, request)
        ticket = None
        if call.log:
            from tickets.models import Ticket

            rows = Ticket.objects.for_org(request.user.org)
            found = rows.filter(conversation=call.log.conversation_id).first()
            ticket = {"id": str(found.pk), "number": found.code} if found else None
        return Response({**call_detail(call, request.user), "ticket": ticket})


class RevealView(PolicyAPIView):
    """The full number, only while one is on the call, and written to the audit log each time."""

    policy_action = "phone.reveal"

    def post(self, request, pk):
        call = get_call(request.user, pk)
        if call.agent_id != request.user.pk or call.status not in (CallStatus.DIALING, CallStatus.ACTIVE):
            engine.refuse("The full number is shown only during your call.")
        audit(request, "phone.number_revealed", target=call)
        return Response({"number": call.number})


# ---------------------------------------------------------------- history and callbacks
class CallListView(PolicyAPIView):
    """?direction &result &team &agent=me &q"""

    policy_action = "phone.history"

    def get(self, request):
        engine.catch_up(request.user.org)
        rows, params = visible_calls(request.user), request.query_params
        for name in ("direction", "result"):
            if value := params.get(name):
                rows = rows.filter(**{name: value})
        if team := params.get("team"):
            rows = rows.filter(team=serializers.UUIDField().run_validation(team))
        if params.get("agent") == "me":
            rows = rows.filter(agent=request.user)
        if q := params.get("q", "").strip():
            from contacts.models import phone_index, phone_key

            found = Q(contact__name__icontains=q) | Q(caller_name__icontains=q)
            if len(phone_key(q)) >= 7:
                found |= Q(number_bidx=phone_index(q))
            rows = rows.filter(found)
        return paginate(self, request, rows, lambda c: call_dict(c, request.user))


class CallView(PolicyAPIView):
    policy_action = "phone.history"

    def get(self, request, pk):
        return Response(call_detail(get_call(request.user, pk), request.user))


def visible_callbacks(user):
    rows = Callback.objects.for_org(user.org).select_related("contact", "team", "assignee", "done_by")
    return teams.only_visible(user, rows)


def get_callback(user, pk) -> Callback:
    row = visible_callbacks(user).filter(pk=pk).first()
    if row is None:
        raise Http404
    return row


def callback_dict(c: Callback, viewer, calendar, now) -> dict:
    left = (
        calendar.seconds_between(now, c.due_at)
        if now < c.due_at
        else -calendar.seconds_between(c.due_at, now)
    )
    state = "breached" if now > c.due_at else "soon" if now > c.soon_at else "ok"
    return {
        "id": str(c.pk),
        "number": phone_for(viewer, c.number),
        "contact": {"id": str(c.contact_id), "name": c.contact.name} if c.contact else None,
        "team": {"id": str(c.team_id), "name": c.team.name},
        "reason": c.reason,
        "reason_label": c.get_reason_display(),
        "note": c.note,
        "times": c.times,
        "status": c.status,
        "assignee": {"id": str(c.assignee_id), "name": c.assignee.full_name} if c.assignee else None,
        "created_at": c.created_at.isoformat(),
        "due_at": c.due_at.isoformat(),
        "timer": {"state": state, "left": left, "running": calendar.is_open(now)},
    }


class CallbackListView(PolicyAPIView):
    """Open callbacks, the most urgent first. ?status=done for the finished ones."""

    policy_action = "callbacks.read"

    def get(self, request):
        engine.catch_up(request.user.org)
        rows = visible_callbacks(request.user)
        if request.query_params.get("status") == "done":
            rows = rows.exclude(status="open").order_by("-done_at")
        else:
            rows = rows.filter(status="open")
        calendar, now = calendar_for(request.user.org), timezone.now()
        return paginate(self, request, rows, lambda c: callback_dict(c, request.user, calendar, now))


class CallbackSerializer(serializers.Serializer):
    status = serializers.ChoiceField(["done", "cancelled"], required=False)
    mine = serializers.BooleanField(required=False)


class CallbackView(PolicyAPIView):
    """PATCH {"mine": true} to take it, {"status": "done"} or "cancelled" to finish it by hand."""

    policy_actions = {"PATCH": "callbacks.update"}

    def patch(self, request, pk):
        row = get_callback(request.user, pk)
        data = CallbackSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values, now = data.validated_data, timezone.now()
        if "mine" in values:
            row.assignee = request.user if values["mine"] else None
        if values.get("status") and row.status == "open":
            row.status, row.done_at, row.done_by = values["status"], now, request.user
        row.save()
        audit(request, "callbacks.updated", target=row, fields=sorted(values), status=row.status)
        return Response(callback_dict(row, request.user, calendar_for(request.user.org), now))


# ---------------------------------------------------------------- wallboard, home, simulator
class WallboardView(PolicyAPIView):
    policy_action = "wallboard.read"

    def get(self, request):
        engine.catch_up(request.user.org)
        teams.seen(request.user)
        return Response(wallboard.wallboard(request.user.org, timezone.now()))


class PhoneHomeView(PolicyAPIView):
    """What the home page adds: my state and calls, callbacks due, and the wallboard for supervisors."""

    policy_action = "phone.home"

    def get(self, request):
        from core.policy import can

        user, now = request.user, timezone.now()
        engine.catch_up(user.org)
        start = wallboard.day_start(calendar_for(user.org), now)
        handled = visible_calls(user).filter(agent=user, answered_at__gte=start).count()
        callbacks = visible_callbacks(user).filter(status="open")
        row = AgentState.objects.for_org(user.org).filter(user=user).first()
        out = {
            "me": {"state": row.state if row else "offline", "handled": handled}
            if can(user, "phone.use")
            else None,
            "callbacks": {"open": callbacks.count(), "late": callbacks.filter(due_at__lt=now).count()},
            "wallboard": wallboard.summary(user.org, now) if can(user, "wallboard.read") else None,
        }
        return Response(out)


class SimulateSerializer(serializers.Serializer):
    contact = serializers.UUIDField(required=False, allow_null=True)
    number = serializers.RegexField(PHONE_RE, required=False)
    keys = serializers.RegexField(r"^[0-9]{0,10}$", required=False, allow_blank=True)
    ignore_hours = serializers.BooleanField(required=False)
    patience = serializers.IntegerField(min_value=5, max_value=900, required=False)
    takes_callback = serializers.BooleanField(required=False)


class SimulateView(PolicyAPIView):
    """GET: the simulated callers on the line. POST: a new one."""

    policy_actions = {"GET": "simulator.use", "POST": "simulator.use"}

    def get(self, request):
        engine.catch_up(request.user.org)
        rows = visible_calls(request.user).filter(direction=Direction.INCOMING, status__in=LIVE)
        settings = engine.call_settings(request.user.org)
        return Response(
            {
                "calls": [call_dict(c, request.user) for c in rows],
                "menu": settings.ivr,
                "open": calendar_for(request.user.org).is_open(timezone.now()),
            }
        )

    def post(self, request):
        data = SimulateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values, org = data.validated_data, request.user.org
        number = values.get("number", "")
        if values.get("contact"):
            contact = contacts(org).filter(pk=values["contact"]).first()
            if contact is None:
                raise serializers.ValidationError({"contact": "Choose one of your contacts."})
            number = contact.phone
        if not number:
            raise serializers.ValidationError({"number": "Enter a number, or choose a contact who has one."})
        with engine.open_engine(org) as e:
            sim = {"takes_callback": bool(values.get("takes_callback"))}
            if values.get("patience"):
                sim["gives_up_at"] = (e.now + timedelta(seconds=values["patience"])).isoformat()
            call = engine.simulate_incoming(
                e,
                number,
                keys=values.get("keys", ""),
                ignore_hours=values.get("ignore_hours", False),
                sim=sim,
            )
            audit(request, "calls.simulated", target=call)
        return Response(call_dict(get_call(request.user, call.pk), request.user), status=201)


class CallerSerializer(serializers.Serializer):
    act = serializers.ChoiceField(["hang_up", "key"])
    key = serializers.RegexField(r"^[0-9*]$", required=False)


class SimulatedCallerView(PolicyAPIView):
    """Play the caller of a simulated call: press a key, ask for a callback (*), or hang up."""

    policy_action = "simulator.use"

    def post(self, request, pk):
        from .providers.base import DIGIT, HUNG_UP, ProviderEvent

        call = get_call(request.user, pk)
        data = CallerSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        if values["act"] == "key" and not values.get("key"):
            raise serializers.ValidationError({"key": "Which key?"})
        if call.provider != "simulated" or call.direction != Direction.INCOMING:
            engine.refuse("Only simulated callers can be played.")
        with engine.open_engine(request.user.org) as e:
            kind = HUNG_UP if values["act"] == "hang_up" else DIGIT
            e.handle_event(ProviderEvent(kind, call.provider_ref, e.now, digit=values.get("key", "")))
        return Response(call_dict(get_call(request.user, pk), request.user))


# ---------------------------------------------------------------- settings
class QueueSerializer(serializers.Serializer):
    team = serializers.UUIDField()
    priority = serializers.IntegerField(min_value=1, max_value=5)
    max_wait_seconds = serializers.IntegerField(min_value=10, max_value=3600)
    overflow_team = serializers.UUIDField(allow_null=True, required=False)
    callback_after_seconds = serializers.IntegerField(min_value=0, max_value=3600)

    def validate(self, attrs):
        if attrs.get("overflow_team") == attrs["team"]:
            raise serializers.ValidationError({"overflow_team": "A queue cannot overflow into itself."})
        return attrs


class CallSettingsSerializer(serializers.Serializer):
    wrap_up_seconds = serializers.IntegerField(min_value=0, max_value=600, required=False)
    ring_seconds = serializers.IntegerField(min_value=5, max_value=120, required=False)
    service_level_seconds = serializers.IntegerField(min_value=5, max_value=600, required=False)
    callback_minutes = serializers.IntegerField(min_value=5, max_value=6000, required=False)
    after_hours = serializers.ChoiceField(AfterHours.choices, required=False)
    auto_calls = serializers.BooleanField(required=False)
    queues = QueueSerializer(many=True, required=False)


def settings_dict(org) -> dict:
    row = engine.call_settings(org)
    found = engine.queues(org)
    return {
        "wrap_up_seconds": row.wrap_up_seconds,
        "ring_seconds": row.ring_seconds,
        "service_level_seconds": row.service_level_seconds,
        "callback_minutes": row.callback_minutes,
        "after_hours": row.after_hours,
        "auto_calls": row.auto_calls,
        "provider": "simulated",
        "queues": [
            {
                "team": str(t.pk),
                "name": t.name,
                "priority": found[t.pk].priority,
                "max_wait_seconds": found[t.pk].max_wait_seconds,
                "overflow_team": str(found[t.pk].overflow_team_id) if found[t.pk].overflow_team_id else None,
                "callback_after_seconds": found[t.pk].callback_after_seconds,
            }
            for t in teams.teams(org)
        ],
    }


class CallSettingsView(PolicyAPIView):
    policy_actions = {"GET": "phone.settings_read", "PUT": "phone.settings_update"}

    def get(self, request):
        return Response(settings_dict(request.user.org))

    @transaction.atomic
    def put(self, request):
        data = CallSettingsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values, org = dict(data.validated_data), request.user.org
        fields = sorted(values)
        engine.queues(org)
        row = engine.call_settings(org)
        for queue in values.pop("queues", []):
            team = teams.get_team(org, queue.pop("team"))
            if queue.get("overflow_team"):
                queue["overflow_team"] = teams.get_team(org, queue["overflow_team"])
            CallQueue.objects.for_org(org).filter(team=team).update(**queue)
        if values:
            CallSettings.objects.for_org(org).filter(pk=row.pk).update(**values)
        audit(request, "phone.settings_updated", org=org, fields=fields)
        return Response(settings_dict(org))


class IvrView(PolicyAPIView):
    """PUT {"tree": ..., "check": true} only looks for problems."""

    policy_actions = {"GET": "ivr.read", "PUT": "ivr.manage"}

    def get(self, request):
        row = engine.call_settings(request.user.org)
        return Response({"tree": row.ivr, "problems": []})

    def put(self, request):
        org = request.user.org
        ids = {str(pk) for pk in teams.teams(org).values_list("pk", flat=True)}
        tree, problems = ivr.check(request.data.get("tree"), ids)
        if request.data.get("check") is True:
            return Response({"tree": tree, "problems": problems})
        if problems:
            return Response({"detail": problems[0]["message"], "problems": problems}, status=400)
        row = engine.call_settings(org)
        CallSettings.objects.for_org(org).filter(pk=row.pk).update(ivr=tree)
        audit(request, "ivr.updated", org=org, menus=len(tree["menus"]))
        return Response({"tree": tree, "problems": []})


# ---------------------------------------------------------------- do not call
class DncSerializer(serializers.Serializer):
    """A number, or a lead: a rep who sees only the last digits can still block the number."""

    number = serializers.RegexField(PHONE_RE, required=False)
    lead = serializers.UUIDField(required=False)
    reason = serializers.CharField(max_length=160, required=False, allow_blank=True)

    def validate(self, attrs):
        if ("number" in attrs) == ("lead" in attrs):
            raise serializers.ValidationError({"number": "Enter a phone number."})
        return attrs


class ContentSerializer(serializers.Serializer):
    content = serializers.CharField(max_length=900_000, trim_whitespace=False)


def dnc_dict(row: DoNotCall, viewer) -> dict:
    return {
        "id": str(row.pk),
        "number": phone_for(viewer, row.number),
        "reason": row.reason,
        "added_by": row.added_by.full_name if row.added_by else None,
        "created_at": row.created_at.isoformat(),
    }


def add_do_not_call(user, number: str, reason: str = "", request=None) -> tuple[DoNotCall, bool]:
    from contacts.models import phone_index

    row, created = DoNotCall.objects.for_org(user.org).get_or_create(
        number_bidx=phone_index(number),
        defaults={"number": number, "reason": reason[:160], "added_by": user},
    )
    if created:
        audit(request, "dnc.added", actor=user, target=row)
    return row, created


class DncListView(PolicyAPIView):
    policy_actions = {"GET": "dnc.read", "POST": "dnc.add"}

    def get(self, request):
        rows = DoNotCall.objects.for_org(request.user.org).select_related("added_by")
        if q := request.query_params.get("q", "").strip():
            from contacts.models import phone_index

            rows = rows.filter(number_bidx=phone_index(q))
        return paginate(self, request, rows, lambda r: dnc_dict(r, request.user))

    def post(self, request):
        data = DncSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        number = data.validated_data.get("number")
        if "lead" in data.validated_data:
            from sales.views import get_lead

            number = get_lead(request.user, data.validated_data["lead"]).phone
        if not number or len(re.sub(r"\D", "", number)) < 7:
            raise serializers.ValidationError({"number": "Enter a complete phone number."})
        reason = data.validated_data.get("reason", "")
        row, created = add_do_not_call(request.user, number, reason, request)
        return Response(dnc_dict(row, request.user), status=201 if created else 200)


class DncView(PolicyAPIView):
    policy_actions = {"DELETE": "dnc.manage"}

    def delete(self, request, pk):
        row = DoNotCall.objects.for_org(request.user.org).filter(pk=pk).first()
        if row is None:
            raise Http404
        audit(request, "dnc.removed", target=row, ending=mask_phone(row.number)[-4:])
        row.delete()
        return Response(status=204)


class DncImportView(PolicyAPIView):
    """A CSV with a column of numbers and, if wanted, one of reasons."""

    policy_action = "dnc.manage"

    @transaction.atomic
    def post(self, request):
        data = ContentSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        columns, rows = read_csv(data.validated_data["content"])
        number_at = find_column(columns, ("phone", "number", "mobile", "phone number", "mobile number"))
        reason_at = find_column(columns, ("reason", "note"))
        if number_at is None:
            raise serializers.ValidationError({"content": "The file needs a column called phone or number."})
        added, known, errors = 0, 0, []
        for line, row in rows:
            number = row[number_at].strip()
            if not PHONE_RE.match(number) or len(re.sub(r"\D", "", number)) < 7:
                errors.append({"row": line, "message": "Not a phone number."})
                continue
            reason = row[reason_at].strip() if reason_at is not None else ""
            _, created = add_do_not_call(request.user, number, reason, request)
            added, known = added + created, known + (not created)
        return Response({"added": added, "known": known, "errors": errors[:200]}, status=201)


class StateHistoryView(PolicyAPIView):
    """How long each person was in each state today, for the supervisor."""

    policy_action = "wallboard.read"

    def get(self, request):
        org, now = request.user.org, timezone.now()
        engine.catch_up(org)
        start = wallboard.day_start(calendar_for(org), now)
        rows = AgentStateLog.objects.for_org(org).filter(Q(ended_at=None) | Q(ended_at__gte=start))
        totals: dict = {}
        for row in rows.select_related("user"):
            seconds = int(((row.ended_at or now) - max(row.started_at, start)).total_seconds())
            person = totals.setdefault(
                row.user_id,
                {"id": str(row.user_id), "name": row.user.full_name, "seconds": dict.fromkeys(State, 0)},
            )
            person["seconds"][row.state] += max(0, seconds)
        return Response({"results": sorted(totals.values(), key=lambda p: p["name"])})
