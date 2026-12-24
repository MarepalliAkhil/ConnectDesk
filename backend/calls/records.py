"""What a call leaves behind: a line in the inbox and in the contact's history, the wrap-up, a ticket."""

from django.db import transaction
from rest_framework.exceptions import ValidationError

from contacts.services import create_contact
from core.audit import audit
from inbox import services as inbox
from inbox.models import CallLog, CallOutcome, Channel, ConversationStatus

from .models import Call, CallStatus, Direction, Disposition, Result

OUTCOME = {
    Result.ANSWERED: CallOutcome.ANSWERED,
    Result.BUSY: CallOutcome.BUSY,
    Result.VOICEMAIL: CallOutcome.VOICEMAIL,
    Result.CALLBACK: CallOutcome.CALLBACK,
}


def write_log(call: Call) -> CallLog | None:
    """Once per call, as soon as it is known who called. Calls of strangers have no history to go to."""
    if call.log_id or call.contact is None or call.status != CallStatus.ENDED:
        return call.log
    label = "Call from" if call.direction == Direction.INCOMING else "Call to"
    conversation = inbox.start_conversation(
        call.org,
        call.contact,
        channel=Channel.PHONE,
        subject=f"{label} {call.contact.name}",
        team=call.team,
        assignee=call.agent,
    )
    conversation.status = ConversationStatus.CLOSED
    conversation.preview = call.get_result_display()
    conversation.created_at = conversation.last_message_at = call.created_at
    conversation.save()
    call.log = CallLog.objects.for_org(call.org).create(
        contact=call.contact,
        conversation=conversation,
        agent=call.agent,
        direction=call.direction,
        number=call.number,
        duration_seconds=call.talk_seconds,
        outcome=OUTCOME.get(call.result, CallOutcome.NO_ANSWER),
        started_at=call.created_at,
    )
    call.save(update_fields=["log"])
    inbox.tell_pages(conversation)
    return call.log


@transaction.atomic
def wrap_up(user, call: Call, values: dict, request=None) -> Call:
    """Disposition and notes, a new contact for a new caller, and a ticket if wanted. May be saved again:
    the wrap-up timer running out does not lose anything."""
    from tickets.services import open_ticket

    call.disposition = values["disposition"]
    notes_changed = values.get("notes", "") != call.notes
    call.notes = values.get("notes", "")
    wants_ticket = values.get("create_ticket")
    if call.contact is None and values.get("contact_name"):
        call.contact = create_contact(user, {"name": values["contact_name"], "phone": call.number}, request)
    if wants_ticket and call.contact is None:
        raise ValidationError({"contact_name": "Give the caller a name to open a ticket for them."})
    if wants_ticket and call.disposition == Disposition.WRONG_NUMBER:
        raise ValidationError({"create_ticket": "A wrong number needs no ticket."})
    if call.wrapped_up_at is None:
        from django.utils import timezone

        call.wrapped_up_at = timezone.now()
    call.save()
    logged = write_log(call)
    if logged:
        logged.notes = " · ".join(p for p in (call.get_disposition_display(), call.notes) if p)
        logged.save(update_fields=["notes"])
        if call.notes and notes_changed:
            inbox.add_note(user, logged.conversation, call.notes, request)
        if wants_ticket and inbox.ticket_of(logged.conversation) is None:
            subject = values.get("ticket_subject") or f"Call with {call.contact.name}"
            open_ticket(user, logged.conversation, {"subject": subject}, request)
    audit(request, "calls.wrapped_up", actor=user, target=call, disposition=call.disposition)
    return call
