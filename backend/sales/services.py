"""Leads, campaigns, the power dialer, outcomes and follow-ups."""

import re
from datetime import timedelta

from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from calls import engine
from calls.models import CallStatus, Result, State
from calls.records import write_log
from contacts.models import Contact, email_index, phone_index
from contacts.services import clean_tags, create_contact
from core.audit import audit
from core.policy import allowed_principals, in_scope
from inbox.canned import plain
from teams import services as teams

from . import compliance
from .models import (
    NOT_REACHED,
    Attempt,
    Campaign,
    CampaignLead,
    CampaignRep,
    DialerSession,
    EntryStatus,
    FollowUp,
    Lead,
    Outcome,
    OutcomeRule,
    Priority,
    Stage,
)

# (stage, minutes until the next try or 0, tries at most). An organisation changes them under Calling rules.
DEFAULT_RULES = {
    Outcome.CONNECTED: (Stage.CONTACTED, 0, 3),
    Outcome.NO_ANSWER: ("", 120, 3),
    Outcome.BUSY: ("", 30, 3),
    Outcome.SWITCHED_OFF: ("", 240, 3),
    Outcome.CALLBACK: (Stage.FOLLOW_UP, 0, 3),
    Outcome.INTERESTED: (Stage.INTERESTED, 0, 3),
    Outcome.NOT_INTERESTED: (Stage.LOST, 0, 3),
    Outcome.CONVERTED: (Stage.CONVERTED, 0, 3),
    Outcome.WRONG_NUMBER: (Stage.LOST, 0, 3),
}
ON_TIME = timedelta(minutes=30)  # a follow-up counts as on time until half an hour after it was due
SKIPS_SHOWN = 10


# ---------------------------------------------------------------- who sees what
def sees_all_reps(user) -> bool:
    return in_scope(user, "sales.all_reps")


def visible_leads(user):
    """A rep's own leads and those on their campaign lists; everybody's for supervisors."""
    rows = Lead.objects.for_org(user.org).select_related("owner", "contact")
    if sees_all_reps(user):
        return rows
    mine = CampaignLead.objects.for_org(user.org).filter(rep=user).values("lead")
    return rows.filter(Q(owner=user) | Q(pk__in=mine))


def visible_campaigns(user):
    rows = Campaign.objects.for_org(user.org)
    if sees_all_reps(user):
        return rows
    return rows.filter(pk__in=CampaignRep.objects.for_org(user.org).filter(user=user).values("campaign"))


def own(user, rows):
    """Follow-ups and attempts: a rep's own, or everybody's."""
    return rows if sees_all_reps(user) else rows.filter(rep=user)


def reps(org):
    """People whose role may use the dialer."""
    return teams.workers(org).filter(role__in=allowed_principals("dialer.use")).select_related("user")


def get_rep(org, user_id, field: str = "owner"):
    membership = reps(org).filter(user=user_id).first()
    if membership is None:
        raise ValidationError({field: "Choose somebody who makes sales calls."})
    return membership.user


# ---------------------------------------------------------------- leads
def same_as(org, *, phone: str = "", email: str = "", exclude=None) -> str:
    """Who already has this number or address: "lead" or "contact", else ""."""
    same = Q()
    if index := phone_index(phone):
        same |= Q(phone_bidx=index)
    if index := email_index(email):
        same |= Q(email_bidx=index)
    if not same:
        return ""
    if Lead.objects.for_org(org).filter(same).exclude(pk=exclude).exists():
        return "lead"
    return "contact" if Contact.objects.for_org(org).filter(same).exists() else ""


@transaction.atomic
def create_lead(user, values: dict, request=None) -> Lead:
    values = dict(values)
    org = user.org
    if values.get("owner"):
        values["owner"] = get_rep(org, values["owner"])
    if not sees_all_reps(user):
        values["owner"] = user  # a rep's own lead, or they could not see it
    if same_as(org, phone=values.get("phone", ""), email=values.get("email", "")) == "lead":
        raise ValidationError({"phone": "There is already a lead with this number or email address."})
    values.setdefault("time_zone", teams.desk_settings(org).time_zone)
    lead = Lead.objects.for_org(org).create(**values)
    from deskai.coaching import rescore

    rescore(lead)
    audit(request, "leads.created", actor=user, target=lead)
    return lead


@transaction.atomic
def update_lead(user, lead: Lead, changes: dict, request=None) -> Lead:
    changes = dict(changes)
    if "owner" in changes:
        if not sees_all_reps(user):
            raise ValidationError({"owner": "Only a supervisor gives a lead to somebody else."})
        changes["owner"] = get_rep(lead.org, changes["owner"]) if changes["owner"] else None
    before = lead.stage
    for name, value in changes.items():
        setattr(lead, name, value)
    if not lead.phone and not lead.email:
        raise ValidationError({"phone": "Give a phone number or an email address."})
    lead.save()
    meta = {"stage": [before, lead.stage]} if lead.stage != before else {}
    from deskai.coaching import rescore

    rescore(lead)
    audit(request, "leads.updated", actor=user, target=lead, fields=sorted(changes), **meta)
    return lead


# ---------------------------------------------------------------- campaigns
def _clean_script(script: str) -> str:
    if unknown := sorted({n for n in PLACEHOLDER.findall(script) if n not in SCRIPT_VALUES}):
        raise ValidationError(
            {"script": f"Unknown placeholder: {', '.join(unknown)}. Use {', '.join(SCRIPT_VALUES)}."}
        )
    return script


PLACEHOLDER = re.compile(r"\{([a-z_]+\.[a-z_]+)\}")
SCRIPT_VALUES = {
    "lead.first_name": lambda lead, rep: lead.first_name,
    "lead.name": lambda lead, rep: lead.name,
    "lead.company": lambda lead, rep: lead.company,
    "agent.first_name": lambda lead, rep: (rep.full_name.split() or [""])[0],
    "business.name": lambda lead, rep: lead.org.name,
}


def script_for(campaign: Campaign | None, lead: Lead, rep) -> str:
    """The script with its placeholders filled in once, as plain text (like a canned response)."""
    if campaign is None:
        return ""

    def value(match):
        name = match.group(1)
        return plain(SCRIPT_VALUES[name](lead, rep)) if name in SCRIPT_VALUES else match.group(0)

    return PLACEHOLDER.sub(value, campaign.script)


@transaction.atomic
def save_campaign(user, campaign: Campaign | None, changes: dict, request=None) -> Campaign:
    changes, org = dict(changes), user.org
    created = campaign is None
    campaign = campaign or Campaign(org=org)
    wanted, lead_ids = changes.pop("reps", None), changes.pop("leads", None)
    if "script" in changes:
        changes["script"] = _clean_script(changes["script"])
    for name, value in changes.items():
        setattr(campaign, name, value)
    if campaign.window_start >= campaign.window_end:
        raise ValidationError({"window_end": "Calling must end after it starts."})
    if Campaign.objects.for_org(org).filter(name=campaign.name).exclude(pk=campaign.pk).exists():
        raise ValidationError({"name": "You already have a campaign with this name."})
    campaign.save()
    if wanted is not None:
        people = [get_rep(org, pk, "reps") for pk in dict.fromkeys(wanted)]
        rows = CampaignRep.objects.for_org(org).filter(campaign=campaign)
        rows.exclude(user__in=people).delete()
        for person in people:
            rows.get_or_create(campaign=campaign, user=person)
        _share_out(campaign)
    if lead_ids:
        add_leads(campaign, Lead.objects.for_org(org).filter(pk__in=lead_ids))
    action = "campaigns.created" if created else "campaigns.updated"
    audit(request, action, actor=user, target=campaign, fields=sorted(changes))
    return campaign


def _share_out(campaign: Campaign) -> None:
    """Leads whose rep left the campaign (or never had one) go to the reps in turn."""
    people = [r.user_id for r in campaign.reps.order_by("pk")]
    entries = CampaignLead.objects.for_org(campaign.org).filter(campaign=campaign, status=EntryStatus.WAITING)
    if not people:
        entries.update(rep=None)
        return
    for i, entry in enumerate(entries.filter(Q(rep=None) | ~Q(rep__in=people))):
        entry.rep_id = people[i % len(people)]
        entry.save(update_fields=["rep"])


def add_leads(campaign: Campaign, leads) -> int:
    """Leads that belong to one of the reps stay with them; the others are dealt out in turn."""
    entries = CampaignLead.objects.for_org(campaign.org).filter(campaign=campaign)
    there = set(entries.values_list("lead", flat=True))
    people = [r.user_id for r in campaign.reps.order_by("pk")]
    position = (entries.aggregate(m=Max("position"))["m"] or 0) + 1
    rows = []
    for lead in leads:
        if lead.pk in there:
            continue
        owner = lead.owner_id if lead.owner_id in people else None
        rep = owner or (people[len(rows) % len(people)] if people else None)
        rows.append(CampaignLead(campaign=campaign, lead=lead, rep_id=rep, position=position + len(rows)))
    entries.bulk_create(rows)
    return len(rows)


# ---------------------------------------------------------------- calling a lead
def _place(e: engine.Engine, rep, lead: Lead, campaign=None, follow_up=None, sim=None) -> Attempt:
    call = e.dial(rep, lead.phone, contact=lead.contact, name=lead.name, sim=sim)
    return Attempt.objects.for_org(lead.org).create(
        call=call, lead=lead, campaign=campaign, rep=rep, follow_up=follow_up, created_at=e.now
    )


def call_lead(rep, lead: Lead, *, follow_up: FollowUp | None = None, request=None, sim=None) -> Attempt:
    """One call from the lead's page or the Today list. The same rules as in a campaign."""
    campaign = follow_up.campaign if follow_up else None
    with engine.open_engine(lead.org) as e:
        no = compliance.refusal(lead, campaign, e.now)
        if no:
            audit(request, "sales.call_refused", actor=rep, target=lead, reason=no.reason)
            blocked = no.reason
        else:
            return _place(e, rep, lead, campaign, follow_up, sim)
    # Outside the block, so the audit line above is kept.
    engine.refuse(f"Not called. {blocked}.")


def rules(org) -> dict:
    """{outcome: (stage, retry minutes, tries)}: the organisation's own, else the defaults."""
    own_rules = {
        r.outcome: (r.stage, r.retry_minutes, r.max_attempts) for r in OutcomeRule.objects.for_org(org)
    }
    return {**{o.value: rule for o, rule in DEFAULT_RULES.items()}, **own_rules}


FORWARD = [Stage.NEW, Stage.CONTACTED, Stage.INTERESTED, Stage.FOLLOW_UP]


def next_stage(now: str, wanted: str) -> str:
    """ "Connected" does not send an interested lead back to contacted; everything else is taken as said."""
    if not wanted:
        return now
    if wanted == Stage.CONTACTED and now in FORWARD and FORWARD.index(now) > FORWARD.index(wanted):
        return now
    return wanted


@transaction.atomic
def record_outcome(rep, attempt: Attempt, values: dict, request=None) -> Attempt:
    """What came of a call: the lead's stage, its place in the campaign, follow-ups, and a contact when it
    was converted. Saved once; a mistake is corrected on the lead."""
    org, now = attempt.org, timezone.now()
    attempt = (
        Attempt.objects.for_org(org)
        .select_for_update(of=("self",))
        .select_related("lead", "campaign", "call", "follow_up")
        .get(pk=attempt.pk)
    )
    if attempt.outcome:
        raise ValidationError({"detail": "The outcome of this call is already saved."})
    if attempt.call.status != CallStatus.ENDED:
        raise ValidationError({"detail": "End the call first."})
    outcome, lead = values["outcome"], attempt.lead
    due_at = values.get("callback_at")
    if outcome == Outcome.CALLBACK and (due_at is None or due_at <= now):
        raise ValidationError({"callback_at": "Choose when to call back, in the future."})
    if outcome not in NOT_REACHED and attempt.call.answered_at is None:
        raise ValidationError({"outcome": "Nobody answered this call."})
    stage, retry, most = rules(org)[outcome]
    attempt.outcome, attempt.notes = outcome, values.get("notes", "")
    attempt.save()
    attempt.call.notes = attempt.notes
    attempt.call.wrapped_up_at = now
    before, lead.stage = lead.stage, next_stage(lead.stage, stage)
    if outcome == Outcome.CONVERTED and lead.contact is None:
        same = engine.find_contact(org, lead.phone)
        fields = {
            "name": lead.name,
            "phone": lead.phone,
            "email": lead.email,
            "tags": lead.tags,
            "owner": rep.pk,
        }
        lead.contact = same or create_contact(rep, fields, request)
    lead.save()
    attempt.call.contact = attempt.call.contact or lead.contact
    attempt.call.save()
    logged = write_log(attempt.call)
    if logged:
        logged.notes = " · ".join(p for p in (attempt.get_outcome_display(), attempt.notes) if p)
        logged.save(update_fields=["notes"])
    if attempt.campaign:
        _move_on(attempt, retry, most, now)
    # Reaching somebody settles what was planned; a call nobody answered does not.
    if outcome not in NOT_REACHED:
        planned = FollowUp.objects.for_org(org).filter(lead=lead, status="open")
        close = Q(due_at__lte=now + ON_TIME)
        if attempt.follow_up_id:
            close |= Q(pk=attempt.follow_up_id)
        planned.filter(close).update(status="done", done_at=now)
        if lead.stage in compliance.FINISHED:
            planned.filter(status="open").update(status="cancelled", done_at=now)
    if outcome == Outcome.CALLBACK:
        plan_follow_up(
            rep,
            lead,
            {
                "due_at": due_at,
                "priority": values.get("priority") or Priority.NORMAL,
                "note": attempt.notes[:300],
            },
            campaign=attempt.campaign,
        )
    from deskai.coaching import after_outcome

    after_outcome(attempt, rep)
    audit(request, "sales.outcome", actor=rep, target=lead, outcome=outcome, stage=[before, lead.stage])
    return attempt


def _move_on(attempt: Attempt, retry: int, most: int, now) -> None:
    entry = (
        CampaignLead.objects.for_org(attempt.org).filter(campaign=attempt.campaign, lead=attempt.lead).first()
    )
    if entry is None:
        return
    entry.attempts += 1
    again = retry and entry.attempts < most and attempt.lead.stage not in compliance.FINISHED
    entry.status = EntryStatus.WAITING if again else EntryStatus.DONE
    entry.next_try_at = now + timedelta(minutes=retry) if again else None
    entry.save()


def settle_unanswered(rep) -> None:
    """Calls the line reported as not answered need no form and no wrap-up: the outcome is known."""
    rows = Attempt.objects.for_org(rep.org).filter(rep=rep, outcome="", call__status=CallStatus.ENDED)
    for attempt in rows.filter(call__answered_at=None).select_related("call"):
        known = {Result.BUSY: Outcome.BUSY, Result.SWITCHED_OFF: Outcome.SWITCHED_OFF}
        record_outcome(rep, attempt, {"outcome": known.get(attempt.call.result, Outcome.NO_ANSWER)})
        with engine.open_engine(rep.org) as e:
            if e.state_of(rep).state == State.WRAP_UP:
                e.finish_wrap_up(rep)


# ---------------------------------------------------------------- the power dialer
def session_of(rep) -> DialerSession | None:
    return DialerSession.objects.for_org(rep.org).select_related("campaign").filter(rep=rep).first()


def start_session(rep, campaign: Campaign, request=None) -> DialerSession:
    if not campaign.active:
        raise ValidationError({"detail": "This campaign is switched off."})
    if not campaign.reps.filter(user=rep).exists():
        raise ValidationError({"detail": "You are not in this campaign."})
    session, _ = DialerSession.objects.for_org(rep.org).update_or_create(
        rep=rep,
        defaults={"campaign": campaign, "state": "running", "started_at": timezone.now(), "skipped": []},
    )
    audit(request, "dialer.started", actor=rep, target=campaign)
    return session


def set_session(rep, state: str, request=None) -> DialerSession:
    session = session_of(rep)
    if session is None or session.state == "ended":
        raise ValidationError({"detail": "Start calling first."})
    session.state = state
    session.save(update_fields=["state"])
    audit(request, f"dialer.{state}", actor=rep, target=session.campaign)
    return session


def waiting_entries(rep, campaign: Campaign, now):
    rows = CampaignLead.objects.for_org(rep.org).filter(
        campaign=campaign, rep=rep, status=EntryStatus.WAITING
    )
    rows = rows.filter(Q(next_try_at=None) | Q(next_try_at__lte=now)).select_related(
        "lead__contact", "lead__org"
    )
    if campaign.order == "score":  # the hottest leads first (deskai/coaching.py)
        return rows.order_by("-lead__score", "position", "pk")
    return rows.order_by("position", "pk")


def dial_next(rep, *, now: bool = False, request=None, sim=None) -> Attempt | None:
    """Call the next lead of the rep's list that may be called now. Those that may not are passed over with
    a reason: for good (do-not-call, no consent), or until their calling hours begin. None: nobody is left.
    `now` ends a wrap-up that is still running."""
    settle_unanswered(rep)
    session = session_of(rep)
    if session is None or session.state != "running":
        engine.refuse("Calling is paused.")
    if not session.campaign.active:
        engine.refuse("This campaign is switched off.")
    if Attempt.objects.for_org(rep.org).filter(rep=rep, outcome="", call__status=CallStatus.ENDED).exists():
        engine.refuse("Save the outcome of your last call first.")
    with engine.open_engine(rep.org) as e:
        if now and e.state_of(rep).state == State.WRAP_UP:
            e.finish_wrap_up(rep)
        for entry in waiting_entries(rep, session.campaign, e.now):
            no = compliance.refusal(entry.lead, session.campaign, e.now)
            if no is None:
                attempt = _place(e, rep, entry.lead, session.campaign, sim=sim)
                session.save(update_fields=["skipped"])
                return attempt
            entry.skip_reason, entry.next_try_at = no.reason, no.again_at
            if no.again_at is None:
                entry.status = EntryStatus.SKIPPED
            entry.save(update_fields=["skip_reason", "next_try_at", "status"])
            row = {"lead": str(entry.lead_id), "name": entry.lead.name, "reason": no.reason}
            session.skipped = [row, *session.skipped][:SKIPS_SHOWN]
            audit(request, "dialer.skipped", actor=rep, target=entry.lead, reason=no.reason)
        session.state = "ended"
        session.save(update_fields=["state", "skipped"])
    return None


def current_attempt(rep) -> Attempt | None:
    """The sales call going on, or the one whose outcome is missing."""
    rows = Attempt.objects.for_org(rep.org).select_related("lead__contact", "lead__org", "campaign", "call")
    return rows.filter(rep=rep, outcome="").order_by("-created_at").first()


# ---------------------------------------------------------------- follow-ups
def plan_follow_up(rep, lead: Lead, values: dict, *, campaign=None, request=None) -> FollowUp:
    """One open follow-up per lead and rep: planning again moves it."""
    row, _ = FollowUp.objects.for_org(lead.org).update_or_create(
        lead=lead,
        rep=rep,
        status="open",
        defaults={**values, "campaign": campaign, "reminded": False},
    )
    audit(request, "follow_ups.planned", actor=rep, target=lead)
    return row


def finish_follow_up(user, row: FollowUp, status: str, request=None) -> FollowUp:
    if row.status == "open":
        row.status, row.done_at = status, timezone.now()
        row.save(update_fields=["status", "done_at"])
        audit(request, "follow_ups.finished", actor=user, target=row, status=status)
    return row


def tags_of(text: str) -> list[str]:
    return clean_tags(re.split(r"[;|]", text))[:10]
