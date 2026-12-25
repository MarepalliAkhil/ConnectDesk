from datetime import datetime, timedelta
from zoneinfo import available_timezones

from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from accounts.serializers import PHONE_RE
from calls import engine
from calls.models import CallStatus
from calls.views import call_dict
from calls.wallboard import percent
from contacts.models import email_index, phone_index, phone_key
from contacts.services import TagsField
from core.audit import audit
from core.masking import phone_for, sees_numbers
from core.utils import paginate
from core.views import PolicyAPIView
from teams.calendar import CLOCK, calendar_for

from . import compliance, importer, services
from .models import (
    Attempt,
    Campaign,
    CampaignLead,
    EntryStatus,
    FollowUp,
    Lead,
    Outcome,
    OutcomeRule,
    Priority,
    Stage,
)
from .performance import performance


class ZoneField(serializers.CharField):
    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if value not in available_timezones():
            raise serializers.ValidationError("Choose a time zone from the list, for example Asia/Kolkata.")
        return value


class LeadSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    phone = serializers.RegexField(PHONE_RE, required=False, allow_blank=True)
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True)
    company = serializers.CharField(max_length=160, required=False, allow_blank=True)
    source = serializers.CharField(max_length=80, required=False, allow_blank=True)
    consent_source = serializers.CharField(max_length=160, required=False, allow_blank=True)
    consent_at = serializers.DateField(required=False, allow_null=True)
    time_zone = ZoneField(max_length=64, required=False)
    owner = serializers.UUIDField(required=False, allow_null=True)
    stage = serializers.ChoiceField(Stage.choices, required=False)
    tags = TagsField(required=False)
    notes = serializers.CharField(max_length=5000, required=False, allow_blank=True)

    def validate_email(self, value):
        return value.lower()

    def validate(self, attrs):
        if not self.partial and not attrs.get("phone") and not attrs.get("email"):
            raise serializers.ValidationError({"phone": "Give a phone number or an email address."})
        return attrs


def lead_dict(lead: Lead, viewer) -> dict:
    return {
        "id": str(lead.pk),
        "name": lead.name,
        "phone": phone_for(viewer, lead.phone),
        "phone_masked": bool(lead.phone) and not sees_numbers(viewer),
        "email": lead.email,
        "company": lead.company,
        "source": lead.source,
        "consent_source": lead.consent_source,
        "consent_at": lead.consent_at.isoformat() if lead.consent_at else None,
        "time_zone": lead.time_zone,
        "owner": {"id": str(lead.owner_id), "name": lead.owner.full_name} if lead.owner else None,
        "stage": lead.stage,
        "stage_label": lead.get_stage_display(),
        "tags": lead.tags,
        "notes": lead.notes,
        "score": lead.score,
        "score_reasons": lead.score_reasons,
        "contact": str(lead.contact_id) if lead.contact_id else None,
        "created_at": lead.created_at.isoformat(),
    }


def attempt_dict(a: Attempt) -> dict:
    return {
        "id": str(a.pk),
        "rep": a.rep.full_name if a.rep else None,
        "campaign": a.campaign.name if a.campaign else None,
        "outcome": a.outcome,
        "outcome_label": a.get_outcome_display() if a.outcome else "",
        "notes": a.notes,
        "talk_seconds": a.call.talk_seconds,
        "at": a.created_at.isoformat(),
    }


def follow_up_dict(f: FollowUp, viewer, now) -> dict:
    return {
        "id": str(f.pk),
        "lead": {"id": str(f.lead_id), "name": f.lead.name, "phone": phone_for(viewer, f.lead.phone)},
        "rep": {"id": str(f.rep_id), "name": f.rep.full_name},
        "campaign": f.campaign.name if f.campaign else None,
        "due_at": f.due_at.isoformat(),
        "overdue": f.status == "open" and f.due_at < now,
        "priority": f.priority,
        "priority_label": f.get_priority_display(),
        "note": f.note,
        "status": f.status,
    }


def get_lead(user, pk) -> Lead:
    lead = services.visible_leads(user).select_related("org").filter(pk=pk).first()
    if lead is None:
        raise Http404
    return lead


def get_campaign(user, pk) -> Campaign:
    campaign = services.visible_campaigns(user).filter(pk=pk).first()
    if campaign is None:
        raise Http404
    return campaign


class LeadListView(PolicyAPIView):
    """?stage &tag &source &owner=<id>|me|none &q &sort=score (highest lead score first)"""

    policy_actions = {"GET": "leads.read", "POST": "leads.create"}

    def get(self, request):
        user, params = request.user, request.query_params
        rows = services.visible_leads(user)
        for name in ("stage", "source"):
            if value := params.get(name):
                rows = rows.filter(**{name: value})
        if tag := params.get("tag", "").strip().lower():
            rows = rows.filter(tags__contains=[tag])
        if owner := params.get("owner"):
            who = {"me": user, "none": None}.get(owner, owner)
            rows = rows.filter(owner=serializers.UUIDField().run_validation(who) if who is owner else who)
        if q := params.get("q", "").strip():
            found = Q(name__icontains=q) | Q(company__icontains=q)
            if "@" in q:
                found |= Q(email_bidx=email_index(q))
            if len(phone_key(q)) >= 7:
                found |= Q(phone_bidx=phone_index(q))
            rows = rows.filter(found)
        if params.get("sort") == "score":
            rows = rows.order_by("-score", "-created_at")
        return paginate(self, request, rows, lambda lead: lead_dict(lead, user))

    def post(self, request):
        data = LeadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        lead = services.create_lead(request.user, data.validated_data, request)
        values = data.validated_data
        same = services.same_as(
            request.user.org, phone=values.get("phone", ""), email=values.get("email", ""), exclude=lead.pk
        )
        return Response({**lead_dict(lead, request.user), "also_a_contact": same == "contact"}, status=201)


class LeadView(PolicyAPIView):
    policy_actions = {"GET": "leads.read", "PATCH": "leads.update"}

    def get(self, request, pk):
        lead, user, now = get_lead(request.user, pk), request.user, timezone.now()
        links = ("rep", "campaign", "call")
        attempts = services.own(user, Attempt.objects.for_org(user.org).filter(lead=lead))
        planned = services.own(user, FollowUp.objects.for_org(user.org).filter(lead=lead))
        no = compliance.refusal(lead, None, now)
        return Response(
            {
                **lead_dict(lead, user),
                "attempts": [attempt_dict(a) for a in attempts.select_related(*links)[:50]],
                "follow_ups": [
                    follow_up_dict(f, user, now)
                    for f in planned.select_related("lead", "rep", "campaign")[:20]
                ],
                "not_callable": no.reason if no else "",
            }
        )

    def patch(self, request, pk):
        lead = get_lead(request.user, pk)
        data = LeadSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        services.update_lead(request.user, lead, data.validated_data, request)
        return Response(lead_dict(lead, request.user))


class ImportSerializer(serializers.Serializer):
    content = serializers.CharField(max_length=900_000, trim_whitespace=False)
    mapping = serializers.JSONField(required=False, allow_null=True)
    commit = serializers.BooleanField(required=False)
    source = serializers.CharField(max_length=80, required=False, allow_blank=True)
    consent_source = serializers.CharField(max_length=160, required=False, allow_blank=True)
    time_zone = ZoneField(max_length=64, required=False)
    owner = serializers.UUIDField(required=False, allow_null=True)
    campaign = serializers.UUIDField(required=False, allow_null=True)


class LeadImportView(PolicyAPIView):
    """Without "commit" it only reports what would happen."""

    policy_action = "leads.import"

    def post(self, request):
        data = ImportSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        campaign = get_campaign(request.user, v["campaign"]) if v.get("campaign") else None
        report = importer.import_leads(
            request.user,
            v["content"],
            mapping=v.get("mapping"),
            commit=v.get("commit", False),
            defaults={k: v.get(k) for k in ("source", "consent_source", "time_zone")},
            owner=v.get("owner"),
            campaign=campaign,
            request=request,
        )
        return Response(report, status=201 if report["imported"] else 200)


class LeadCallView(PolicyAPIView):
    """Call this lead now, by hand."""

    policy_action = "dialer.use"

    def post(self, request, pk):
        lead = get_lead(request.user, pk)
        services.settle_unanswered(request.user)
        services.call_lead(request.user, lead, request=request)
        return Response(dialer_dict(request.user), status=201)


# ---------------------------------------------------------------- campaigns
class ClockField(serializers.RegexField):
    def __init__(self, **kwargs):
        super().__init__(CLOCK, **kwargs)


class CampaignSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    script = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    window_start = ClockField(required=False)
    window_end = ClockField(required=False)
    active = serializers.BooleanField(required=False)
    order = serializers.ChoiceField(choices=["added", "score"], required=False)
    reps = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=100)
    leads = serializers.ListField(child=serializers.UUIDField(), required=False, max_length=2000)


def progress(campaigns, user) -> dict:
    """{campaign id: counts}, of a rep's own list or of everybody's."""
    rows = services.own(user, CampaignLead.objects.for_org(user.org).filter(campaign__in=campaigns))
    counts = (
        rows.order_by()
        .values("campaign")
        .annotate(
            total=Count("pk"),
            waiting=Count("pk", filter=Q(status=EntryStatus.WAITING)),
            done=Count("pk", filter=Q(status=EntryStatus.DONE)),
            skipped=Count("pk", filter=Q(status=EntryStatus.SKIPPED)),
            converted=Count("pk", filter=Q(lead__stage=Stage.CONVERTED)),
        )
    )
    return {row.pop("campaign"): row for row in counts}


NOTHING = {"total": 0, "waiting": 0, "done": 0, "skipped": 0, "converted": 0}


def campaign_dict(c: Campaign, counts: dict) -> dict:
    return {
        "id": str(c.pk),
        "name": c.name,
        "script": c.script,
        "window_start": c.window_start,
        "window_end": c.window_end,
        "active": c.active,
        "order": c.order,
        "reps": [{"id": str(r.user_id), "name": r.user.full_name} for r in c.reps.select_related("user")],
        "progress": counts.get(c.pk, NOTHING),
    }


class CampaignListView(PolicyAPIView):
    policy_actions = {"GET": "campaigns.read", "POST": "campaigns.manage"}

    def get(self, request):
        rows = services.visible_campaigns(request.user)
        counts = progress(rows, request.user)
        people = [{"id": str(m.user_id), "name": m.user.full_name} for m in services.reps(request.user.org)]
        response = paginate(self, request, rows, lambda c: campaign_dict(c, counts))
        response.data["people"] = people
        response.data["placeholders"] = list(services.SCRIPT_VALUES)
        return response

    def post(self, request):
        data = CampaignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        campaign = services.save_campaign(request.user, None, data.validated_data, request)
        return Response(campaign_dict(campaign, progress([campaign], request.user)), status=201)


class CampaignView(PolicyAPIView):
    """GET adds the leads of the campaign, with why any was skipped. PATCH {"leads": [...]} adds leads."""

    policy_actions = {"GET": "campaigns.read", "PATCH": "campaigns.manage"}

    def get(self, request, pk):
        user = request.user
        campaign = get_campaign(user, pk)
        rows = services.own(user, CampaignLead.objects.for_org(user.org).filter(campaign=campaign))
        rows = rows.select_related("lead", "rep")
        if status := request.query_params.get("status"):
            rows = rows.filter(status=status)

        def entry(e):
            return {
                "id": str(e.pk),
                "lead": {"id": str(e.lead_id), "name": e.lead.name, "phone": phone_for(user, e.lead.phone)},
                "rep": e.rep.full_name if e.rep else None,
                "stage_label": e.lead.get_stage_display(),
                "status": e.status,
                "attempts": e.attempts,
                "skip_reason": e.skip_reason,
                "next_try_at": e.next_try_at.isoformat() if e.next_try_at else None,
            }

        response = paginate(self, request, rows, entry)
        response.data["campaign"] = campaign_dict(campaign, progress([campaign], user))
        return response

    def patch(self, request, pk):
        campaign = get_campaign(request.user, pk)
        data = CampaignSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        services.save_campaign(request.user, campaign, data.validated_data, request)
        return Response(campaign_dict(campaign, progress([campaign], request.user)))


# ---------------------------------------------------------------- the dialer
def dialer_dict(user) -> dict:
    session = services.session_of(user)
    attempt = services.current_attempt(user)
    now = timezone.now()
    out = {"session": None, "attempt": None, "next_at": None}
    if session:
        counts = CampaignLead.objects.for_org(user.org).filter(campaign=session.campaign, rep=user)
        waiting = counts.filter(status=EntryStatus.WAITING)
        later = waiting.filter(next_try_at__gt=now).order_by("next_try_at").first()
        out["session"] = {
            "state": session.state,
            "campaign": {"id": str(session.campaign_id), "name": session.campaign.name},
            "skipped": session.skipped,
            "waiting": services.waiting_entries(user, session.campaign, now).count(),
            "total": counts.count(),
            "done": counts.exclude(status=EntryStatus.WAITING).count(),
        }
        out["next_at"] = later.next_try_at.isoformat() if later else None
    if attempt:
        call = attempt.call
        out["attempt"] = {
            "id": str(attempt.pk),
            "lead": lead_dict(attempt.lead, user),
            "script": services.script_for(attempt.campaign, attempt.lead, user),
            "campaign": attempt.campaign.name if attempt.campaign else None,
            "call": call_dict(call, user),
            "ended": call.status == CallStatus.ENDED,
            "answered": call.answered_at is not None,
        }
    return out


class DialerView(PolicyAPIView):
    """GET: where I am. POST {"campaign": id}: start calling. PATCH {"state": "paused"|"running"|"ended"}."""

    policy_actions = {"GET": "dialer.use", "POST": "dialer.use", "PATCH": "dialer.use"}

    def get(self, request):
        engine.catch_up(request.user.org)
        services.settle_unanswered(request.user)
        return Response(dialer_dict(request.user))

    def post(self, request):
        pk = serializers.UUIDField().run_validation(request.data.get("campaign") or None)
        services.start_session(request.user, get_campaign(request.user, pk), request)
        return Response(dialer_dict(request.user), status=201)

    def patch(self, request):
        state = serializers.ChoiceField(["paused", "running", "ended"]).run_validation(
            request.data.get("state")
        )
        services.set_session(request.user, state, request)
        return Response(dialer_dict(request.user))


class DialerNextView(PolicyAPIView):
    """Call the next lead. {"now": true} does not wait for the wrap-up timer."""

    policy_action = "dialer.use"

    def post(self, request):
        engine.catch_up(request.user.org)
        services.dial_next(request.user, now=request.data.get("now") is True, request=request)
        return Response(dialer_dict(request.user))


class OutcomeSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(Outcome.choices)
    notes = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    callback_at = serializers.DateTimeField(required=False, allow_null=True)
    priority = serializers.ChoiceField(Priority.choices, required=False)


class OutcomeView(PolicyAPIView):
    policy_action = "sales.outcome"

    def post(self, request, pk):
        user = request.user
        attempt = Attempt.objects.for_org(user.org).filter(pk=pk, rep=user).first()
        if attempt is None:
            raise Http404
        data = OutcomeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        attempt = services.record_outcome(user, attempt, data.validated_data, request)
        return Response({**attempt_dict(attempt), "stage": attempt.lead.stage, "lead": str(attempt.lead_id)})


# ---------------------------------------------------------------- follow-ups
class FollowUpSerializer(serializers.Serializer):
    lead = serializers.UUIDField()
    due_at = serializers.DateTimeField()
    priority = serializers.ChoiceField(Priority.choices, required=False)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class FollowUpChangeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(["done", "cancelled"], required=False)
    due_at = serializers.DateTimeField(required=False)
    priority = serializers.ChoiceField(Priority.choices, required=False)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


def end_of_today(org, now) -> datetime:
    zone = calendar_for(org).zone
    day = now.astimezone(zone).date() + timedelta(days=1)
    return datetime.combine(day, datetime.min.time(), tzinfo=zone)


def follow_ups(user):
    rows = FollowUp.objects.for_org(user.org).select_related("lead", "rep", "campaign")
    return services.own(user, rows)


class FollowUpListView(PolicyAPIView):
    """Open follow-ups by time, then priority. ?when=today: due before midnight, the overdue ones first."""

    policy_actions = {"GET": "follow_ups.read", "POST": "follow_ups.update"}

    def get(self, request):
        now = timezone.now()
        rows = follow_ups(request.user).filter(status="open")
        if request.query_params.get("when") == "today":
            rows = rows.filter(due_at__lt=end_of_today(request.user.org, now))
        if request.query_params.get("rep") == "me":
            rows = rows.filter(rep=request.user)
        return paginate(self, request, rows, lambda f: follow_up_dict(f, request.user, now))

    def post(self, request):
        data = FollowUpSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        lead = get_lead(request.user, values.pop("lead"))
        if values["due_at"] <= timezone.now():
            raise serializers.ValidationError({"due_at": "Choose a time in the future."})
        services.get_rep(request.user.org, request.user.pk, "lead")
        row = services.plan_follow_up(request.user, lead, values, request=request)
        return Response(follow_up_dict(row, request.user, timezone.now()), status=201)


class FollowUpView(PolicyAPIView):
    policy_actions = {"PATCH": "follow_ups.update"}

    def patch(self, request, pk):
        row = get_follow_up(request.user, pk)
        data = FollowUpChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        status = values.pop("status", None)
        if values:
            for name, value in values.items():
                setattr(row, name, value)
            if "due_at" in values:
                row.reminded = False
            row.save()
            audit(request, "follow_ups.changed", target=row, fields=sorted(values))
        if status:
            services.finish_follow_up(request.user, row, status, request)
        return Response(follow_up_dict(row, request.user, timezone.now()))


def get_follow_up(user, pk) -> FollowUp:
    row = follow_ups(user).filter(pk=pk).first()
    if row is None:
        raise Http404
    return row


class FollowUpCallView(PolicyAPIView):
    """Make the planned call."""

    policy_action = "dialer.use"

    def post(self, request, pk):
        row = get_follow_up(request.user, pk)
        if row.status != "open" or row.rep_id != request.user.pk:
            engine.refuse("This follow-up is not on your list.")
        services.settle_unanswered(request.user)
        lead = get_lead(request.user, row.lead_id)
        services.call_lead(request.user, lead, follow_up=row, request=request)
        return Response(dialer_dict(request.user), status=201)


# ---------------------------------------------------------------- rules, performance, home
class RuleSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(Outcome.choices)
    stage = serializers.ChoiceField(Stage.choices, allow_blank=True)
    retry_minutes = serializers.IntegerField(min_value=0, max_value=60 * 24 * 30)
    max_attempts = serializers.IntegerField(min_value=1, max_value=20)


def rules_list(org) -> list[dict]:
    return [
        {
            "outcome": key,
            "label": Outcome(key).label,
            "stage": stage,
            "retry_minutes": retry,
            "max_attempts": most,
        }
        for key, (stage, retry, most) in services.rules(org).items()
    ]


class RulesView(PolicyAPIView):
    policy_actions = {"GET": "sales.rules_read", "PUT": "sales.rules_manage"}

    def get(self, request):
        return Response({"results": rules_list(request.user.org)})

    @transaction.atomic
    def put(self, request):
        data = RuleSerializer(data=request.data.get("rules"), many=True)
        data.is_valid(raise_exception=True)
        org = request.user.org
        for rule in data.validated_data:
            rule = dict(rule)
            OutcomeRule.objects.for_org(org).update_or_create(outcome=rule.pop("outcome"), defaults=rule)
        audit(request, "sales.rules_updated", org=org, count=len(data.validated_data))
        return Response({"results": rules_list(org)})


class PerformanceView(PolicyAPIView):
    """?period=day|week &rep=<id>. A rep always gets their own numbers only."""

    policy_action = "sales.performance"

    def get(self, request):
        period = "week" if request.query_params.get("period") == "week" else "day"
        rep = None
        if value := request.query_params.get("rep"):
            rep = services.get_rep(request.user.org, serializers.UUIDField().run_validation(value), "rep")
        return Response(performance(request.user, timezone.now(), period, rep))


class SalesHomeView(PolicyAPIView):
    """A rep: today's follow-ups, campaigns and my conversion. Whoever sees all reps: the leaderboard."""

    policy_action = "sales.home"

    def get(self, request):
        user, now = request.user, timezone.now()
        week = performance(user, now, "week")
        out = {"rep": None, "leaderboard": week["reps"][:10] if services.sees_all_reps(user) else None}
        if services.reps(user.org).filter(user=user).exists() and not services.sees_all_reps(user):
            today = follow_ups(user).filter(status="open", due_at__lt=end_of_today(user.org, now))
            campaigns = services.visible_campaigns(user).filter(active=True)
            counts = progress(campaigns, user)
            mine = week["reps"][0] if week["reps"] else None
            out["rep"] = {
                "follow_ups": [follow_up_dict(f, user, now) for f in today[:8]],
                "follow_ups_total": today.count(),
                "overdue": today.filter(due_at__lt=now).count(),
                "campaigns": [
                    {
                        "id": str(c.pk),
                        "name": c.name,
                        **{k: counts.get(c.pk, NOTHING)[k] for k in ("total", "waiting", "converted")},
                        "percent": percent(
                            counts.get(c.pk, NOTHING)["total"] - counts.get(c.pk, NOTHING)["waiting"],
                            counts.get(c.pk, NOTHING)["total"],
                        ),
                    }
                    for c in campaigns
                ],
                "calls": mine["calls"] if mine else 0,
                "conversion_percent": mine["conversion_percent"] if mine else None,
            }
        return Response(out)
