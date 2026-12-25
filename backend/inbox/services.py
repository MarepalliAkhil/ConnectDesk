"""Conversations and messages. Every way in (email, chat, form, call) and out (reply, note) is here, so the
rules hold whichever page, ticket or public form calls them."""

import hashlib
import re
import secrets

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from contacts import services as contact_services
from core.audit import audit
from notifications.services import group_name, notify, push_group, push_realtime, queue_email
from teams import services as teams

from .models import (
    CallLog,
    Channel,
    Conversation,
    ConversationStatus,
    Message,
    MessageKind,
)

REFERENCE = re.compile(r"\[ref:([0-9a-f]{20})\]")


def visible_conversations(user):
    rows = Conversation.objects.for_org(user.org).select_related("contact__company", "team")
    return teams.only_visible(user, rows.select_related("assignee", "ticket", "org"))


def ticket_of(conversation: Conversation):
    return getattr(conversation, "ticket", None)


def customer_messages(conversation: Conversation):
    """What the customer may read. Internal notes never leave the team."""
    rows = conversation.messages.filter(kind__in=[MessageKind.INCOMING, MessageKind.OUTGOING])
    return rows.select_related("author").order_by("created_at")


def searching(user, rows, text: str):
    """Subject, customer, ticket number, or words in any message."""
    hit = Message.objects.for_org(user.org).filter(conversation=OuterRef("pk"), body__icontains=text)
    found = Q(subject__icontains=text) | contact_services.matching(text, "contact__") | Exists(hit)
    number = re.fullmatch(r"(?:CD-?)?0*(\d{1,9})", text.strip(), re.I)
    if number:
        found |= Q(ticket__number=int(number.group(1)))
    return rows.filter(found)


# ---------------------------------------------------------------- live updates
def _audience(conversation: Conversation):
    """User ids of those who may see the conversation and work with it."""
    from core.policy import load_policy
    from teams.models import TeamMember

    org = conversation.org
    everywhere = load_policy()["scopes"]["desk.all_teams"]["allowed"]
    in_team = TeamMember.objects.for_org(org).filter(team=conversation.team_id).values("user")
    rows = teams.workers(org).filter(
        Q(role__in=everywhere) | Q(user__in=in_team) | Q(user=conversation.assignee_id)
    )
    return list(rows.values_list("user", flat=True))


def tell_pages(conversation: Conversation) -> None:
    """Open pages reload their lists. It has no title, so no toast appears."""
    payload = {"kind": "desk_changed", "conversation": str(conversation.pk)}

    def send():
        for user_id in _audience(conversation):
            push_realtime(user_id, conversation.org_id, payload)

    transaction.on_commit(send)


def chat_group(conversation: Conversation) -> str:
    return group_name(conversation.pk).replace("user_", "chat_")


def visitor_message(message: Message) -> dict:
    author = message.author.full_name.split()[0] if message.author and message.author.full_name else ""
    return {
        "id": str(message.pk),
        "from": "visitor" if message.kind == MessageKind.INCOMING else "team",
        "author": author,
        "body": message.body,
        "created_at": message.created_at.isoformat(),
    }


# ---------------------------------------------------------------- messages
def _add(conversation: Conversation, kind: str, body: str, author=None) -> Message:
    now = timezone.now()
    message = Message.objects.for_org(conversation.org).create(
        conversation=conversation, kind=kind, body=body, author=author, created_at=now
    )
    if kind != MessageKind.NOTE:
        conversation.preview = " ".join(body.split())[:160]
        conversation.last_message_at = now
        conversation.unread = kind == MessageKind.INCOMING
        conversation.save(update_fields=["preview", "last_message_at", "unread"])
    tell_pages(conversation)
    return message


def _check_open(conversation: Conversation) -> None:
    if conversation.merged_into_id:
        raise ValidationError({"detail": "This conversation was merged into another one. Continue there."})
    ticket = ticket_of(conversation)
    if ticket and ticket.status == "closed":
        raise ValidationError({"detail": f"{ticket.code} is closed. Reopen it first."})


@transaction.atomic
def start_conversation(
    org, contact, *, channel: str, subject: str, team=None, priority: str = "normal", assignee=None
) -> Conversation:
    now = timezone.now()
    return Conversation.objects.for_org(org).create(
        contact=contact,
        channel=channel,
        subject=" ".join(subject.split())[:200] or "(no subject)",
        team=team or teams.desk_settings(org).default_team or teams.teams(org).first(),
        priority=priority,
        assignee=assignee,
        created_at=now,
        last_message_at=now,
    )


@transaction.atomic
def receive(conversation: Conversation, body: str) -> Message:
    """The customer wrote. A conversation that was waiting for them, or a solved ticket, opens again."""
    from tickets.services import customer_answered

    already_waiting = conversation.unread
    message = _add(conversation, MessageKind.INCOMING, body)
    from deskai.triage import on_first_message

    on_first_message(conversation)
    ticket = ticket_of(conversation)
    if ticket:
        customer_answered(ticket)
    elif conversation.status != ConversationStatus.OPEN:
        conversation.status = ConversationStatus.OPEN
        conversation.save(update_fields=["status"])
    # One notification until somebody has looked, not one per line of a chat.
    if conversation.assignee_id and not already_waiting:
        notify(
            conversation.assignee,
            org=conversation.org,
            kind="customer_replied",
            title=f"{conversation.contact.name} wrote",
            body=conversation.preview,
            link=f"/inbox/{conversation.pk}",
            email=False,
        )
    return message


@transaction.atomic
def reply(user, conversation: Conversation, body: str, request=None) -> Message:
    """Answer the customer on their own channel: in the chat window, or by email."""
    from tickets.services import team_answered

    _check_open(conversation)
    if conversation.channel != Channel.CHAT and not conversation.contact.email:
        raise ValidationError({"detail": "This customer has no email address. Call them and log the call."})
    ticket = ticket_of(conversation)
    if conversation.assignee_id is None and teams.may_be_assigned(conversation.team, user):
        # Whoever answers first takes it, so two people do not answer the same customer.
        conversation.assignee = user
        conversation.save(update_fields=["assignee"])
    message = _add(conversation, MessageKind.OUTGOING, body, user)
    if ticket:
        team_answered(ticket, conversation.assignee)
    elif conversation.status == ConversationStatus.CLOSED:
        conversation.status = ConversationStatus.OPEN
        conversation.save(update_fields=["status"])
    if conversation.channel == Channel.CHAT:
        payload = {"kind": "chat_message", "message": visitor_message(message)}
        transaction.on_commit(lambda: push_group(chat_group(conversation), payload))
    else:
        email_customer(
            conversation,
            kind="customer_reply",
            subject=f"Re: {conversation.subject}",
            body=f"{body}\n\n{user.full_name.split()[0]}, {conversation.org.name}",
        )
    audit(request, "inbox.replied", actor=user, target=conversation, channel=conversation.channel)
    return message


def email_customer(conversation: Conversation, *, kind: str, subject: str, body: str, thread=True):
    """Every email to a customer goes through here. It carries only the text it is given."""
    ticket = ticket_of(conversation)
    code = f" ({ticket.code})" if ticket else ""
    reference = f" [ref:{conversation.thread_token}]" if thread else ""
    room = 200 - len(code) - len(reference)
    return queue_email(
        to_email=conversation.contact.email,
        org=conversation.org,
        kind=kind,
        subject=f"{subject[:room]}{code}{reference}",
        body=body,
    )


@transaction.atomic
def add_note(user, conversation: Conversation, body: str, request=None) -> Message:
    if conversation.merged_into_id:
        raise ValidationError({"detail": "This conversation was merged into another one. Continue there."})
    message = _add(conversation, MessageKind.NOTE, body, user)
    audit(request, "inbox.noted", actor=user, target=conversation)
    return message


@transaction.atomic
def update_conversation(user, conversation: Conversation, changes: dict, request=None) -> Conversation:
    """Status, priority, team, assignee, tags, unread. With a ticket, the ticket's own rules decide."""
    if conversation.merged_into_id:
        raise ValidationError({"detail": "This conversation was merged into another one. Continue there."})
    changes = dict(changes)
    own = {k: changes.pop(k) for k in ("tags", "unread") if k in changes}
    for name, value in own.items():
        setattr(conversation, name, value)
    # Only what changed is written: a message may arrive at the same moment.
    conversation.save(update_fields=list(own))
    ticket = ticket_of(conversation)
    if ticket and changes:
        from tickets.services import update_ticket

        if "status" in changes:
            raise ValidationError({"status": f"Change the status on the ticket, {ticket.code}."})
        update_ticket(user, ticket, changes, request)
        conversation.refresh_from_db()
    elif changes:
        if "team" in changes:
            conversation.team = teams.get_team(conversation.org, changes["team"])
            if conversation.assignee and not teams.may_be_assigned(conversation.team, conversation.assignee):
                conversation.assignee = None
        if "assignee" in changes:
            who = changes["assignee"]
            conversation.assignee = teams.get_assignee(conversation.team, who) if who else None
        for name in ("status", "priority"):
            if name in changes:
                setattr(conversation, name, changes[name])
        conversation.save(update_fields=["team", "assignee", "status", "priority"])
    if set(own) | set(changes) != {"unread"}:
        fields = sorted([*own, *changes])
        audit(request, "inbox.updated", actor=user, target=conversation, fields=fields)
    tell_pages(conversation)
    return conversation


# ---------------------------------------------------------------- ways in
@transaction.atomic
def receive_email(org, *, from_email: str, from_name: str = "", subject: str = "", body: str):
    """An email from a customer. The reference in the subject continues its conversation, but only for the
    address that conversation is with: someone else who has the subject line starts a new one."""
    contact = contact_services.contact_for(org, email=from_email, name=from_name)
    match = REFERENCE.search(subject)
    conversation = None
    if match:
        rows = Conversation.objects.for_org(org).select_related("merged_into", "ticket", "contact")
        conversation = rows.filter(thread_token=match.group(1)).first()
        if conversation and conversation.merged_into_id:
            conversation = conversation.merged_into
        if conversation and conversation.contact.email_bidx != contact.email_bidx:
            conversation = None
        ticket = ticket_of(conversation) if conversation else None
        if ticket and ticket.status == "closed":
            conversation = None  # closed for good: a new question starts a new conversation
    created = conversation is None
    if created:
        title = REFERENCE.sub("", subject).strip()
        conversation = start_conversation(org, contact, channel=Channel.EMAIL, subject=title)
    receive(conversation, body)
    audit(None, "inbox.email_received", org=org, target=conversation, new=created)
    return conversation, created


@transaction.atomic
def start_chat(org, *, name: str, email: str, message: str, team=None) -> tuple[Conversation, str]:
    """A visitor opens a chat. Returns the secret their browser keeps; only its hash is stored."""
    contact = contact_services.contact_for(org, email=email, name=name)
    first_line = " ".join(message.split())
    conversation = start_conversation(org, contact, channel=Channel.CHAT, subject=first_line[:80], team=team)
    secret = secrets.token_urlsafe(32)
    conversation.visitor_hash = digest(secret)
    conversation.save(update_fields=["visitor_hash"])
    receive(conversation, message)
    for member in teams.available_members(conversation.team):
        notify(
            member.user,
            org=org,
            kind="chat_waiting",
            title=f"{contact.name} is waiting in the chat",
            body=conversation.preview,
            link=f"/inbox/{conversation.pk}",
            email=False,
        )
    return conversation, secret


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def chat_for(secret: str) -> Conversation | None:
    """The chat a visitor's secret opens, or None. The secret is the only key: no organisation is known
    yet, which is why tests/test_org_scoping.py lists this file."""
    if not secret or len(secret) > 100:
        return None
    rows = Conversation.everything.select_related("org", "contact", "assignee", "ticket")
    conversation = rows.filter(visitor_hash=digest(secret)).first()
    if conversation is None or conversation.merged_into_id:
        # Merged: the chat has ended for the visitor. They never see the other conversation, because nobody
        # checked that the address they typed is theirs.
        return None
    return conversation


def chat_is_over(conversation: Conversation) -> bool:
    ticket = ticket_of(conversation)
    return bool(ticket and ticket.status == "closed")


@transaction.atomic
def log_call(user, contact, values: dict, request=None) -> CallLog:
    """Write down a call. It is its own conversation on the phone channel, so it shows in the inbox."""
    label = "Call from" if values["direction"] == "incoming" else "Call to"
    conversation = start_conversation(
        user.org,
        contact,
        channel=Channel.PHONE,
        subject=f"{label} {contact.name}",
        team=teams.teams(user.org).filter(members__user=user).first(),
        assignee=user,
    )
    if values["outcome"] != "callback":
        conversation.status = ConversationStatus.CLOSED
    conversation.preview = " ".join(values.get("notes", "").split())[:160]
    conversation.save()
    call = CallLog.objects.for_org(user.org).create(
        contact=contact,
        conversation=conversation,
        agent=user,
        **{**values, "number": values.get("number") or contact.phone},
    )
    if call.notes:
        Message.objects.for_org(user.org).create(
            conversation=conversation, kind=MessageKind.NOTE, body=call.notes, author=user
        )
    audit(request, "calls.logged", actor=user, target=call, direction=call.direction, outcome=call.outcome)
    tell_pages(conversation)
    return call
