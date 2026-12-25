"""The cards Desk AI can prepare. A card is an ai.AIProposal row, but never one of the chat assistant's
tools: the person reads exactly what will happen and presses Confirm; only then does the module's normal
service run, with its own permission checks, and the change is audited as theirs. The model never chooses
a card or its arguments: next_actions() builds them from records, and create_card() builds them again on
the server when a person clicks."""

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from ai.tools import ToolDenied, _detail, create_proposal, proposal_dict
from core.audit import audit
from core.policy import can


def _conversation(user, args):
    from inbox.services import visible_conversations

    row = visible_conversations(user).filter(pk=args["conversation"]).first()
    if row is None:
        raise ToolDenied("You can no longer open this conversation.")
    return row


def notify_supervisor(user, args, request):
    from notifications.services import notify
    from tickets.services import supervisors

    conversation = _conversation(user, args)
    told = 0
    for person in supervisors(user.org):
        if person.pk == user.pk:
            continue
        notify(
            person,
            org=user.org,
            kind="escalation_risk",
            title=f"Risk of escalation: {conversation.subject[:80]}",
            body=f"{user.full_name} asks you to look at this conversation.",
            link=f"/inbox/{conversation.pk}",
        )
        told += 1
    audit(request, "deskai.escalation_flagged", actor=user, target=conversation, told=told)
    return {
        "summary": f"{told} supervisor{'s' if told != 1 else ''} told."
        if told
        else "There is no other supervisor to tell."
    }


def set_team(user, args, request):
    from inbox.services import update_conversation

    conversation = _conversation(user, args)
    update_conversation(user, conversation, {"team": args["team"]}, request)
    conversation.refresh_from_db()
    return {"summary": f"Moved to {conversation.team.name}."}


def send_article(user, args, request):
    from inbox.services import reply
    from kb.models import Article

    from .assist import article_url, first_name

    conversation = _conversation(user, args)
    if not can(user, "tickets.reply") and not can(user, "inbox.reply"):
        raise ToolDenied("Your role may not answer customers.")
    article = Article.objects.for_org(user.org).filter(pk=args["article"]).first()
    if article is None or not article.is_public:
        raise ToolDenied("This article is no longer public.")
    hello = first_name(conversation.contact)
    body = (
        f"Hi {hello or 'there'},\n\nThis guide should help: {article.title}\n{article_url(article)}\n\n"
        "Tell me if it does not."
    )
    reply(user, conversation, body, request)
    return {"summary": f"Sent “{article.title}” to the customer."}


def offer_callback(user, args, request):
    from calls.engine import open_engine
    from calls.models import Callback
    from contacts.models import phone_index

    conversation = _conversation(user, args)
    phone = conversation.contact.phone
    if not phone:
        raise ToolDenied("This customer has no phone number.")
    with open_engine(user.org) as e:
        rows = Callback.objects.for_org(user.org)
        if rows.filter(status="open", team=conversation.team, number_bidx=phone_index(phone)).exists():
            return {"summary": "This customer is on the callback list already."}
        seconds = e.settings.callback_minutes * 60
        rows.create(
            number=phone,
            contact=conversation.contact,
            team=conversation.team,
            reason="requested",
            note=f"Offered from the conversation “{conversation.subject[:80]}”.",
            created_at=e.now,
            due_at=e.calendar.after(e.now, seconds),
            soon_at=e.calendar.after(e.now, seconds * 0.8),
            assignee=user,
        )
    audit(request, "deskai.callback_offered", actor=user, target=conversation)
    return {"summary": "Added to the callback list, for you. Tell the customer when to expect the call."}


def merge(user, args, request):
    from inbox.services import ticket_of
    from tickets.services import merge_tickets, visible_tickets

    conversation = _conversation(user, args)
    mine = ticket_of(conversation)
    keep = visible_tickets(user).filter(pk=args["ticket"]).first()
    if mine is None or keep is None:
        raise ToolDenied("One of the tickets is gone.")
    merge_tickets(user, keep, mine, request)
    return {"summary": f"Merged into {keep.code}.", "link": f"/tickets/{keep.pk}"}


def kb_draft(user, args, request):
    from kb.actions import _execute

    return _execute(user, args, request)


KINDS = {
    "notify_supervisor": ("deskai.cards", notify_supervisor),
    "set_team": ("deskai.cards", set_team),
    "send_article": ("deskai.cards", send_article),
    "offer_callback": ("callbacks.update", offer_callback),
    "merge": ("tickets.merge", merge),
    "kb_draft": ("kb.suggest", kb_draft),
}


def confirm(user, proposal_id, request=None) -> dict | None:
    """The person pressed Confirm on their own card. The action's permission is checked again now, and the
    module's service checks its own rules. A card works once, and only until it expires."""
    from ai.models import AIProposal
    from ai.models import ProposalStatus as P

    with transaction.atomic():
        rows = AIProposal.objects.for_org(user.org).select_for_update(of=("self",))
        proposal = rows.filter(pk=proposal_id, user=user, tool__startswith="desk_").first()
        if proposal is None:
            return None
        if proposal.status != P.PENDING:
            raise ValidationError({"detail": "This card was already used."})
        kind = proposal.tool.removeprefix("desk_")
        action, run = KINDS.get(kind, (None, None))
        if proposal.expires_at <= timezone.now():
            proposal.status, proposal.result = P.EXPIRED, {"summary": "This card expired. Ask again."}
        elif run is None or not can(user, action):
            proposal.status, proposal.result = P.FAILED, {"summary": "Your role may not do that."}
        else:
            import json

            try:
                with transaction.atomic():
                    proposal.result = run(user, json.loads(proposal.args), request)
                proposal.status = P.DONE
            except (ToolDenied, APIException) as exc:
                proposal.status, proposal.result = P.FAILED, {"summary": _detail(exc)}
        proposal.decided_at = timezone.now()
        proposal.save(update_fields=["status", "result", "decided_at"])
        audit(
            request, "deskai.card_confirmed", actor=user, target=proposal, card=kind, status=proposal.status
        )
    return proposal_dict(proposal)


def cancel(user, proposal_id, request=None) -> dict | None:
    from ai.models import AIProposal
    from ai.models import ProposalStatus as P

    with transaction.atomic():
        rows = AIProposal.objects.for_org(user.org).select_for_update(of=("self",))
        proposal = rows.filter(pk=proposal_id, user=user, tool__startswith="desk_").first()
        if proposal is None:
            return None
        if proposal.status == P.PENDING:
            proposal.status, proposal.decided_at = P.CANCELLED, timezone.now()
            proposal.save(update_fields=["status", "decided_at"])
            audit(request, "deskai.card_cancelled", actor=user, target=proposal, card=proposal.tool)
    return proposal_dict(proposal)


def create_card(user, kind: str, conversation, request=None) -> dict:
    """The person clicked a suggestion. Its arguments are worked out again here, from the records."""
    from inbox.services import ticket_of

    from . import assist
    from .models import Triage

    if kind not in KINDS:
        raise ValidationError({"kind": "Unknown suggestion."})
    if kind == "kb_draft":
        from kb.services import draft_from_ticket

        ticket = ticket_of(conversation)
        if ticket is None or ticket.status not in assist.DONE:
            raise ValidationError({"detail": "Only a solved ticket can become an article."})
        draft = draft_from_ticket(ticket, user)
        args = {"title": draft["title"], "body": draft["body"], "ticket": str(ticket.pk)}
        summary = (
            f"Save a draft article “{draft['title']}”. It stays internal until an editor publishes it."
            f"\n\n{draft['body'][:600]}"
        )
    else:
        mood = assist.sentiment(conversation)
        from kb.search import find

        hits = find(
            conversation.org,
            f"{conversation.subject}\n"
            + "\n".join(
                m.body for m in conversation.messages.filter(kind="incoming").order_by("-created_at")[:2]
            ),
            public_only=True,
            limit=3,
        )
        triage_row = (
            Triage.objects.for_org(conversation.org)
            .select_related("team", "duplicate")
            .filter(conversation=conversation)
            .first()
        )
        found = next(
            (a for a in assist.next_actions(user, conversation, mood, hits, triage_row) if a["kind"] == kind),
            None,
        )
        if found is None:
            raise ValidationError({"detail": "This suggestion no longer applies."})
        args = {k: v for k, v in found.items() if k in ("team", "article", "ticket")}
        args["conversation"] = str(conversation.pk)
        subject, label = conversation.subject[:80], found["label"]
        summary = {
            "notify_supervisor": f"Tell the supervisors that “{subject}” may escalate. {found['reason']}",
            "set_team": f"Move “{subject}” to {label.removeprefix('Escalate to ')}.",
            "send_article": "Send the customer a message with the link to "
            f"“{label.removeprefix('Send article: ')}”.",
            "offer_callback": f"Put {conversation.contact.name} on the callback list of "
            f"{conversation.team.name}, for you.",
            "merge": f"Merge this ticket into {label.removeprefix('Merge into ')}. Its messages go there.",
        }[kind]
    args["conversation"] = str(conversation.pk)
    proposal = create_proposal(user, f"desk_{kind}", args, summary)
    from . import feedback

    feedback.record(
        user,
        "kb" if kind == "kb_draft" else "assist",
        f"card:{kind}",
        str(conversation.pk),
        "rules",
        accepted=True,
    )
    return proposal_dict(proposal)
