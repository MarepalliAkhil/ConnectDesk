"""The rules of the module. The API, the assistant and the demo seed all go through these functions, so a
rule written here holds everywhere."""

from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from core.audit import audit
from core.policy import can
from core.product import at_least
from files.models import StoredFile

from .models import Note

MANAGES_ALL = "supervisor"  # this role and those above it may change anyone's notes


def visible_notes(user):
    return Note.objects.for_org(user.org).select_related("author", "attachment")


def may_edit(user, note: Note) -> bool:
    return can(user, "notes.update") and (note.author_id == user.pk or at_least(user.role, MANAGES_ALL))


def _attachment(user, file_id):
    """Only a file the person uploaded themselves, in this organisation, can be attached."""
    if file_id is None:
        return None
    stored = StoredFile.objects.for_org(user.org).filter(pk=file_id, owner=user).first()
    if stored is None:
        raise ValidationError({"attachment": "Upload the file first."})
    return stored


@transaction.atomic
def create_note(user, *, title: str, body: str = "", pinned: bool = False, attachment=None, request=None):
    note = Note.objects.for_org(user.org).create(
        author=user, title=title.strip(), body=body, pinned=pinned, attachment=_attachment(user, attachment)
    )
    audit(request, "notes.created", actor=user, target=note)
    if pinned:
        _tell_everyone(user, note)
    return note


@transaction.atomic
def update_note(user, note: Note, changes: dict, request=None) -> Note:
    if not may_edit(user, note):
        raise PermissionDenied("You can change only your own notes.")
    newly_pinned = changes.get("pinned") and not note.pinned
    if "attachment" in changes and changes["attachment"] != note.attachment_id:
        note.attachment = _attachment(user, changes["attachment"])
    for field in ("title", "body", "pinned"):
        if field in changes:
            setattr(note, field, changes[field])
    note.save()
    audit(request, "notes.updated", actor=user, target=note, fields=sorted(changes))
    if newly_pinned:
        _tell_everyone(user, note)
    return note


@transaction.atomic
def delete_note(user, note: Note, request=None) -> None:
    if not may_edit(user, note):
        raise PermissionDenied("You can delete only your own notes.")
    audit(request, "notes.deleted", actor=user, target=note)
    note.delete()


def _tell_everyone(user, note: Note) -> None:
    """A pinned note is for the whole organisation: a bell notification for each of the others."""
    from notifications.services import notify
    from orgs.models import Membership

    others = Membership.objects.filter(org=note.org, is_active=True, user__is_active=True)
    for membership in others.exclude(user=user).select_related("user"):
        notify(
            membership.user,
            org=note.org,
            kind="note_shared",
            title=f"{user.full_name} pinned a note",
            body=note.title,
            link="/notes",
            email=False,
        )
