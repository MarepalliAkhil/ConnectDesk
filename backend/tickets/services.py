"""The rules of tickets. The pages, the public form, the demo data and the tick all use these functions."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.audit import audit
from inbox import services as inbox
from inbox.models import Channel, Conversation, ConversationStatus, Message, MessageKind
from notifications.services import notify
from teams import services as teams
from teams.models import DeskSettings

from . import sla
from .models import DONE, Status, Survey, Ticket

CONVERSATION_STATUS = {
    Status.PENDING: ConversationStatus.PENDING,
    Status.RESOLVED: ConversationStatus.CLOSED,
    Status.CLOSED: ConversationStatus.CLOSED,
}


def visible_tickets(user):
    rows = Ticket.objects.for_org(user.org).select_related(
        "contact__company", "team", "assignee", "conversation", "merged_into", "org"
    )
    return teams.only_visible(user, rows)


def _lock(ticket: Ticket) -> Ticket:
    """The row as it is now, locked until the transaction ends."""
    return (
        Ticket.objects.for_org(ticket.org)
        .select_for_update(of=("self",))
        .select_related("conversation", "contact", "team", "assignee", "org")
        .get(pk=ticket.pk)
    )


def _next_number(org) -> int:
    teams.desk_settings(org)
    row = DeskSettings.objects.for_org(org).select_for_update().get()
    number = row.next_ticket
    row.next_ticket = number + 1
    row.save(update_fields=["next_ticket"])
    return number


def _mirror(ticket: Ticket) -> None:
    """The conversation follows its ticket (inbox.models.Conversation)."""
    conversation = ticket.conversation
    conversation.status = CONVERSATION_STATUS.get(ticket.status, ConversationStatus.OPEN)
    conversation.priority = ticket.priority
    conversation.team, conversation.assignee = ticket.team, ticket.assignee
    conversation.save(update_fields=["status", "priority", "team", "assignee"])


def _save(ticket: Ticket, now) -> None:
    sla.refresh(ticket, sla.desk_for(ticket.org), now)
    ticket.save()
    _mirror(ticket)
    inbox.tell_pages(ticket.conversation)


def _tell_assignee(ticket: Ticket, by=None) -> None:
    if ticket.assignee and ticket.assignee != by:
        notify(
            ticket.assignee,
            org=ticket.org,
            kind="ticket_assigned",
            title=f"{ticket.code} is yours",
            body=f"{ticket.subject} ({ticket.get_priority_display()} priority)",
            link=f"/tickets/{ticket.pk}",
        )


def _assign_in_turn(ticket: Ticket, now) -> None:
    if ticket.assignee is None and ticket.team.auto_assign:
        ticket.assignee = teams.next_in_turn(ticket.team, now)


# ---------------------------------------------------------------- opening
@transaction.atomic
def open_ticket(user, conversation: Conversation, values: dict, request=None) -> Ticket:
    """Make a ticket of a conversation. `user` is None when a customer's form did it."""
    conversation = Conversation.objects.for_org(conversation.org).select_for_update().get(pk=conversation.pk)
    if inbox.ticket_of(conversation) or conversation.merged_into_id:
        raise ValidationError({"detail": "This conversation already has a ticket."})
    now, org = timezone.now(), conversation.org
    team = teams.get_team(org, values["team"]) if values.get("team") else conversation.team
    assignee = conversation.assignee
    if values.get("assignee"):
        assignee = teams.get_assignee(team, values["assignee"])
    elif assignee and not teams.may_be_assigned(team, assignee):
        assignee = None
    ticket = Ticket(
        org=org,
        number=_next_number(org),
        conversation=conversation,
        contact=conversation.contact,
        subject=values.get("subject") or conversation.subject,
        priority=values.get("priority") or conversation.priority,
        type=values.get("type") or "question",
        team=team,
        assignee=assignee,
        created_at=now,
    )
    # Someone answered before it became a ticket: the first answer is already there.
    if conversation.messages.filter(kind=MessageKind.OUTGOING).exists():
        ticket.first_responded_at = now
        ticket.status = Status.OPEN
    _assign_in_turn(ticket, now)
    _save(ticket, now)
    audit(request, "tickets.created", actor=user, target=ticket, number=ticket.number)
    _tell_assignee(ticket, by=user)
    return ticket


@transaction.atomic
def create_ticket(user, contact, values: dict, request=None) -> Ticket:
    """A ticket somebody opens by hand, for example after a call. `message` becomes an internal note."""
    team = teams.get_team(user.org, values["team"]) if values.get("team") else None
    conversation = inbox.start_conversation(
        user.org,
        contact,
        channel=Channel.EMAIL if contact.email else Channel.PHONE,
        subject=values["subject"],
        team=team,
        priority=values.get("priority") or "normal",
    )
    if values.get("message"):
        inbox.add_note(user, conversation, values["message"], request)
    return open_ticket(user, conversation, values, request)


@transaction.atomic
def ticket_from_form(org, *, name: str, email: str, subject: str, message: str, team=None) -> Ticket:
    """The public contact form."""
    from contacts.services import contact_for

    contact = contact_for(org, email=email, name=name)
    conversation = inbox.start_conversation(org, contact, channel=Channel.FORM, subject=subject, team=team)
    inbox.receive(conversation, message)
    ticket = open_ticket(None, conversation, {})
    conversation = ticket.conversation
    # The visitor's own words are not repeated: the form must not be a way to send text to strangers.
    inbox.email_customer(
        conversation,
        kind="ticket_received",
        subject=f"{org.name}: we received your message",
        body=(
            f"Hello,\n\nThank you for writing to {org.name}. Your ticket number is {ticket.code}, and we "
            "will answer by email. To add something, reply to this email and keep the subject as it is."
        ),
    )
    return ticket


# ---------------------------------------------------------------- changing
def _set_status(ticket: Ticket, status: str, now) -> None:
    before, was_done = ticket.status, ticket.is_done
    ticket.status = status
    if status in DONE:
        if not was_done:
            sla.resume(ticket, now)
            ticket.resolved_at = now
        return
    if was_done:
        # Opened again: the time it counted as solved is not held against the team.
        ticket.pauses = [*ticket.pauses, [ticket.resolved_at.isoformat(), None]]
        ticket.resolved_at = None
        if status != Status.PENDING:
            sla.resume(ticket, now)
    elif status == Status.PENDING:
        sla.pause(ticket, now)
    elif before == Status.PENDING:
        sla.resume(ticket, now)


def _may_change(ticket: Ticket) -> None:
    if ticket.merged_into_id:
        raise ValidationError({"detail": "This ticket was merged into another one. Change that one."})


@transaction.atomic
def update_ticket(user, ticket: Ticket, changes: dict, request=None) -> Ticket:
    """Status, priority, type, subject, team and assignee (None takes it away from everyone)."""
    now, ticket = timezone.now(), _lock(ticket)
    _may_change(ticket)
    before = {"status": ticket.status, "assignee": ticket.assignee_id}
    if "team" in changes and str(changes["team"]) != str(ticket.team_id):
        ticket.team = teams.get_team(ticket.org, changes["team"])
        if ticket.assignee and not teams.may_be_assigned(ticket.team, ticket.assignee):
            ticket.assignee = None
    if "assignee" in changes:
        who = changes["assignee"]
        ticket.assignee = teams.get_assignee(ticket.team, who) if who else None
    elif "team" in changes:
        _assign_in_turn(ticket, now)
    for name in ("priority", "type", "subject"):
        if name in changes:
            setattr(ticket, name, changes[name])
    if changes.get("status", ticket.status) != ticket.status:
        _set_status(ticket, changes["status"], now)
    _save(ticket, now)
    meta = {"fields": sorted(changes)}
    if ticket.status != before["status"]:
        meta["status"] = [before["status"], ticket.status]
    audit(request, "tickets.updated", actor=user, target=ticket, **meta)
    if ticket.assignee_id != before["assignee"]:
        _tell_assignee(ticket, by=user)
    if ticket.status == Status.RESOLVED and before["status"] not in DONE:
        send_survey(ticket)
    return ticket


def team_answered(ticket: Ticket, assignee=None) -> None:
    """Called for every answer to the customer (inbox.services.reply)."""
    now, ticket = timezone.now(), _lock(ticket)
    if ticket.first_responded_at is None:
        ticket.first_responded_at = now
    if ticket.status == Status.NEW:
        ticket.status = Status.OPEN
    if ticket.assignee is None:
        ticket.assignee = assignee
    _save(ticket, now)


def customer_answered(ticket: Ticket) -> None:
    """The customer wrote: a ticket that waited for them, or was solved, is open again."""
    now, ticket = timezone.now(), _lock(ticket)
    if ticket.status in (Status.PENDING, Status.RESOLVED):
        _set_status(ticket, Status.OPEN, now)
        _save(ticket, now)
        audit(None, "tickets.reopened", target=ticket)


@transaction.atomic
def merge_tickets(user, keep: Ticket, other: Ticket, request=None) -> Ticket:
    """The messages of `other` move into `keep`; `other` is closed and points there. Only for tickets of
    the same customer, so nobody is ever shown someone else's messages."""
    if keep.pk == other.pk:
        raise ValidationError({"other": "Choose a different ticket."})
    now = timezone.now()
    first, second = sorted((keep, other), key=lambda t: str(t.pk))  # always the same order of locks
    locked = {t.pk: t for t in (_lock(first), _lock(second))}
    keep, other = locked[keep.pk], locked[other.pk]
    _may_change(keep)
    _may_change(other)
    if keep.contact_id != other.contact_id:
        raise ValidationError(
            {"other": "These tickets are from two different contacts. Merge the contacts first."}
        )
    if keep.is_done:
        raise ValidationError(
            {"detail": f"{keep.code} is {keep.get_status_display().lower()}. Reopen it first."}
        )
    org = keep.org
    Message.objects.for_org(org).filter(conversation=other.conversation).update(
        conversation=keep.conversation
    )
    other.conversation.calls.update(conversation=keep.conversation)
    if other.conversation.unread:
        keep.conversation.unread, other.conversation.unread = True, False
        keep.conversation.save(update_fields=["unread"])
    other.conversation.merged_into = keep.conversation
    other.conversation.save(update_fields=["merged_into", "unread"])
    other.surveys.filter(answered_at=None).delete()
    if other.first_responded_at and keep.first_responded_at is None:
        keep.first_responded_at = max(other.first_responded_at, keep.created_at)
    if not other.is_done:
        _set_status(other, Status.CLOSED, now)
    other.status = Status.CLOSED
    other.merged_into = keep
    _save(other, now)
    _save(keep, now)
    inbox.add_note(user, keep.conversation, f"{other.code} was merged into this ticket.", request)
    audit(request, "tickets.merged", actor=user, target=keep, merged=other.number)
    return keep


# ---------------------------------------------------------------- satisfaction survey
def _hash(raw: str) -> str:
    return hashlib.sha256((raw or "").encode()).hexdigest()


def send_survey(ticket: Ticket) -> Survey | None:
    """One link per solved ticket. Solving it again replaces a link nobody used; once a customer has
    answered they are not asked again."""
    if not ticket.contact.email or ticket.surveys.exclude(answered_at=None).exists():
        return None
    ticket.surveys.all().delete()
    raw, now = secrets.token_urlsafe(32), timezone.now()
    survey = Survey.objects.for_org(ticket.org).create(
        ticket=ticket,
        agent=ticket.assignee,
        token_hash=_hash(raw),
        created_at=now,
        expires_at=now + timedelta(days=settings.SURVEY_DAYS),
    )
    inbox.email_customer(
        ticket.conversation,
        kind="csat_survey",
        subject=f"How did {ticket.org.name} do?",
        body=(
            f"Hello,\n\nWe marked your ticket {ticket.code} as solved. How was our help? One question, and "
            f"you can add a comment. The link works once, for {settings.SURVEY_DAYS} days.\n\n"
            f"{settings.SITE_URL}/survey?token={raw}"
        ),
        thread=False,
    )
    return survey


def find_survey(raw: str, *, lock: bool = False) -> tuple[Survey | None, str]:
    """The survey of a link, and "ok", "used", "expired" or "invalid"."""
    rows = Survey.everything.select_related("ticket", "org")
    if lock:
        rows = rows.select_for_update(of=("self",))
    survey = rows.filter(token_hash=_hash(raw)).first() if raw else None
    if survey is None:
        return None, "invalid"
    if survey.answered_at:
        return survey, "used"
    if survey.expires_at <= timezone.now():
        return survey, "expired"
    return survey, "ok"


@transaction.atomic
def answer_survey(raw: str, rating: int, comment: str = "") -> str:
    survey, state = find_survey(raw, lock=True)
    if state != "ok":
        return state
    survey.rating, survey.comment, survey.answered_at = rating, comment, timezone.now()
    survey.save(update_fields=["rating", "comment", "answered_at"])
    audit(None, "surveys.answered", org=survey.org, target=survey.ticket, rating=rating)
    return "ok"


# ---------------------------------------------------------------- the tick
def _supervisors(org):
    """Everyone who watches over the teams: supervisors, or the admins where there is no supervisor."""
    people = teams.workers(org).select_related("user")
    return [m.user for m in people.filter(role="supervisor")] or [m.user for m in people.filter(role="admin")]


ALERTS = {
    # name: (what it is about, has it been dealt with)
    "first": ("first answer", lambda t: t.first_responded_at is not None),
    "resolution": ("solution", lambda t: False),
}


@transaction.atomic
def alert(ticket_id, org, now) -> tuple[int, int]:
    """Send what one ticket owes: a warning to its assignee when a deadline is near, an escalation to the
    supervisors when it has passed. Returns (warnings, escalations). The row is locked and its flags are
    saved in the same transaction, so two ticks at once send one message."""
    rows = Ticket.objects.for_org(org).select_for_update(skip_locked=True, of=("self",))
    ticket = rows.select_related("assignee", "org", "contact").filter(pk=ticket_id).first()
    if ticket is None or ticket.is_done:
        return 0, 0
    warnings = escalations = 0
    link = f"/tickets/{ticket.pk}"
    for name, (what, dealt_with) in ALERTS.items():
        soon, due = getattr(ticket, f"{name}_soon_at"), getattr(ticket, f"{name}_due_at")
        if dealt_with(ticket):
            continue
        if due and due < now:
            if getattr(ticket, f"{name}_escalated"):
                continue
            for person in _supervisors(org):
                owner = ticket.assignee.full_name if ticket.assignee else "nobody"
                notify(
                    person,
                    org=org,
                    kind="sla_breached",
                    title=f"{ticket.code} missed its {what} target",
                    body=f"{ticket.subject}. Assigned to {owner}, {ticket.get_priority_display()} priority.",
                    link=link,
                )
            setattr(ticket, f"{name}_escalated", True)
            setattr(ticket, f"{name}_warned", True)  # too late for a warning
            escalations += 1
            audit(None, "sla.escalated", target=ticket, about=name, number=ticket.number)
        elif soon and soon < now and not getattr(ticket, f"{name}_warned"):
            for person in [ticket.assignee] if ticket.assignee else _supervisors(org):
                notify(
                    person,
                    org=org,
                    kind="sla_warning",
                    title=f"{ticket.code}: the {what} is due soon",
                    body=f"{ticket.subject}. Less than 20 percent of the time is left.",
                    link=link,
                )
            setattr(ticket, f"{name}_warned", True)
            warnings += 1
            audit(None, "sla.warned", target=ticket, about=name, number=ticket.number)
    flags = [f"{name}_{flag}" for name in ALERTS for flag in ("warned", "escalated")]
    ticket.save(update_fields=flags)
    return warnings, escalations
