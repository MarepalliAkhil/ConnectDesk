"""Contacts and companies: finding, duplicates, merging and the history of a customer."""

import re
from collections import defaultdict

from django.db import transaction
from django.db.models import Q
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from core.audit import audit
from core.tasks import module_hooks
from teams.services import only_visible, workers

from .models import Company, Contact, ContactNote, email_index, phone_index, phone_key

MAX_TAGS = 10


class TagsField(serializers.ListField):
    """Lower-case labels without repeats. Used by contacts and conversations."""

    child = serializers.CharField(max_length=30)

    def __init__(self, **kwargs):
        super().__init__(max_length=MAX_TAGS, **kwargs)

    def to_internal_value(self, data):
        return clean_tags(super().to_internal_value(data))


def clean_tags(tags) -> list[str]:
    return sorted({" ".join(t.lower().split()) for t in tags} - {""})


def contacts(org):
    return Contact.objects.for_org(org).select_related("company", "owner")


def companies(org):
    return Company.objects.for_org(org)


def matching(text: str, prefix: str = "") -> Q:
    """Contacts by part of the name or company, or by the exact email or phone number."""
    found = Q(**{f"{prefix}name__icontains": text}) | Q(**{f"{prefix}company__name__icontains": text})
    if "@" in text:
        found |= Q(**{f"{prefix}email_bidx": email_index(text)})
    if len(phone_key(text)) >= 7:
        found |= Q(**{f"{prefix}phone_bidx": phone_index(text)})
    return found


def _check(org, values: dict, contact: Contact | None = None) -> dict:
    """Links must stay inside the organisation, and a contact needs a way to be reached."""
    values = dict(values)
    if values.get("company"):
        values["company"] = companies(org).filter(pk=values["company"]).first()
        if values["company"] is None:
            raise ValidationError({"company": "Choose one of your companies."})
    if values.get("owner"):
        membership = workers(org).filter(user=values["owner"]).select_related("user").first()
        if membership is None:
            raise ValidationError({"owner": "Choose someone in your organisation."})
        values["owner"] = membership.user
    email = values.get("email", contact.email if contact else "")
    phone = values.get("phone", contact.phone if contact else "")
    if not email and not phone:
        raise ValidationError({"email": "Give an email address or a phone number."})
    return values


@transaction.atomic
def create_contact(user, values: dict, request=None) -> Contact:
    contact = contacts(user.org).create(**_check(user.org, values))
    audit(request, "contacts.created", actor=user, target=contact)
    return contact


@transaction.atomic
def update_contact(user, contact: Contact, changes: dict, request=None) -> Contact:
    for name, value in _check(user.org, changes, contact).items():
        setattr(contact, name, value)
    contact.save()
    audit(request, "contacts.updated", actor=user, target=contact, fields=sorted(changes))
    return contact


def contact_for(org, *, email: str, name: str = "") -> Contact:
    """The contact with this address, made on the first message. An existing name is never overwritten:
    whoever fills in a public form could type anybody's address."""
    email = email.strip().lower()
    found = contacts(org).filter(email_bidx=email_index(email)).order_by("created_at").first()
    return found or contacts(org).create(name=name.strip() or email.split("@")[0], email=email)


def add_note(user, contact: Contact, body: str, request=None) -> ContactNote:
    note = ContactNote.objects.for_org(user.org).create(contact=contact, author=user, body=body)
    audit(request, "contacts.noted", actor=user, target=contact)
    return note


# ---------------------------------------------------------------- duplicates
def duplicates_of(contact: Contact):
    same = Q()
    if contact.email_bidx:
        same |= Q(email_bidx=contact.email_bidx)
    if contact.phone_bidx:
        same |= Q(phone_bidx=contact.phone_bidx)
    rows = contacts(contact.org).exclude(pk=contact.pk)
    return rows.filter(same) if same else rows.none()


def duplicate_groups(org) -> list[dict]:
    """Contacts that share an email address or a phone number, grouped."""
    by_value: dict = defaultdict(list)
    for pk, email, phone in Contact.objects.for_org(org).values_list("pk", "email_bidx", "phone_bidx"):
        for kind, value in (("email", email), ("phone", phone)):
            if value:
                by_value[kind, value].append(pk)
    groups: dict = {}
    for (kind, _), ids in by_value.items():
        if len(ids) > 1:
            groups.setdefault(frozenset(ids), set()).add(kind)
    return [{"ids": ids, "same": sorted(kinds)} for ids, kinds in groups.items()]


@transaction.atomic
def merge_contacts(user, keep: Contact, other: Contact, request=None) -> Contact:
    """Everything of `other` moves to `keep`, blanks are filled in, and `other` is deleted."""
    if keep.pk == other.pk:
        raise ValidationError({"other": "Choose a different contact."})
    org = user.org
    # Locked in a fixed order, so two people merging the same pair cannot block each other.
    pair = Contact.objects.for_org(org).select_for_update().filter(pk__in=[keep.pk, other.pk]).order_by("pk")
    rows = {c.pk: c for c in pair}
    if len(rows) != 2:
        raise ValidationError({"other": "That contact no longer exists."})
    keep, other = rows[keep.pk], rows[other.pk]
    for name in ("email", "phone", "company_id", "language", "owner_id"):
        if not getattr(keep, name):
            setattr(keep, name, getattr(other, name))
    keep.tags = clean_tags([*keep.tags, *other.tags])[:MAX_TAGS]
    keep.notes = "\n\n".join(n for n in (keep.notes, other.notes) if n)
    keep.save()
    moved = 0
    # Every link any module has to a contact, so a new module cannot be forgotten here.
    for link in Contact._meta.get_fields(include_hidden=True):
        if link.auto_created and link.one_to_many:
            rows = link.related_model.objects.for_org(org).filter(**{link.field.name: other})
            moved += rows.update(**{link.field.name: keep})
    audit(request, "contacts.merged", actor=user, target=keep, merged=str(other.pk), moved=moved)
    other.delete()
    return keep


# ---------------------------------------------------------------- history
CHANNEL_LABEL = {"email": "Email", "chat": "Web chat", "phone": "Phone call", "form": "Contact form"}


def timeline(user, contact: Contact, limit: int = 100) -> list[dict]:
    """Every conversation, ticket, call and note of a contact, newest first. An agent sees only the
    conversations, tickets and calls they could open."""
    from inbox.models import CallLog
    from inbox.services import visible_conversations
    from tickets.services import visible_tickets

    org = user.org
    seen = visible_conversations(user).filter(contact=contact)
    out = []
    # A phone conversation is shown once, as its call.
    for c in seen.filter(calls=None, merged_into=None)[:limit]:
        out.append(
            {
                "kind": "conversation",
                "id": str(c.pk),
                "title": f"{CHANNEL_LABEL[c.channel]}: {c.subject}",
                "text": c.preview,
                "at": c.created_at,
                "link": f"/inbox/{c.pk}",
            }
        )
    for t in visible_tickets(user).filter(contact=contact)[:limit]:
        out.append(
            {
                "kind": "ticket",
                "id": str(t.pk),
                "title": f"{t.code}: {t.subject}",
                "text": t.get_status_display(),
                "at": t.created_at,
                "link": f"/tickets/{t.pk}",
            }
        )
    calls = CallLog.objects.for_org(org).filter(contact=contact).select_related("agent")
    for call in only_visible(user, calls, "conversation__")[:limit]:
        minutes = f"{call.duration_seconds // 60} min {call.duration_seconds % 60} s"
        out.append(
            {
                "kind": "call",
                "id": str(call.pk),
                "title": f"{call.get_direction_display()} call: {call.get_outcome_display()}",
                "text": " · ".join(p for p in (minutes, call.notes) if p),
                "at": call.started_at,
                "link": f"/inbox/{call.conversation_id}",
            }
        )
    for note in ContactNote.objects.for_org(org).filter(contact=contact).select_related("author")[:limit]:
        author = note.author.full_name if note.author else "Someone who left"
        out.append(
            {
                "kind": "note",
                "id": str(note.pk),
                "title": f"Note by {author}",
                "text": note.body,
                "at": note.created_at,
                "link": "",
            }
        )
    for _, entries in module_hooks("timeline", "entries"):
        out += entries(user, contact, limit)
    out.sort(key=lambda row: row["at"], reverse=True)
    return [{**row, "at": row["at"].isoformat()} for row in out[:limit]]


# ---------------------------------------------------------------- companies
def clean_domain(value: str) -> str:
    return re.sub(r"^(https?://)?(www\.)?|/.*$", "", value.strip().lower())


@transaction.atomic
def save_company(user, company: Company | None, changes: dict, request=None) -> Company:
    created = company is None
    company = company or Company(org=user.org)
    for name, value in changes.items():
        setattr(company, name, value)
    company.domain = clean_domain(company.domain)
    company.save()
    action = "companies.created" if created else "companies.updated"
    audit(request, action, actor=user, target=company, fields=sorted(changes))
    return company
