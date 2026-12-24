from django.db.models import Q
from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response

from core.audit import audit
from core.utils import paginate
from core.views import PolicyAPIView
from files.storage import download_response, file_dict

from . import services
from .models import Note


class NoteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=160)
    body = serializers.CharField(max_length=20_000, required=False, allow_blank=True)
    pinned = serializers.BooleanField(required=False)
    attachment = serializers.UUIDField(required=False, allow_null=True)


def note_dict(note: Note, user) -> dict:
    return {
        "id": str(note.id),
        "title": note.title,
        "body": note.body,
        "pinned": note.pinned,
        "author": note.author.full_name if note.author else None,
        "attachment": file_dict(note.attachment),
        "created_at": note.created_at.isoformat(),
        "updated_at": note.updated_at.isoformat(),
        "can_edit": services.may_edit(user, note),
    }


class NoteListView(PolicyAPIView):
    policy_actions = {"GET": "notes.read", "POST": "notes.create"}

    def get(self, request):
        notes = services.visible_notes(request.user)
        q = request.query_params.get("q", "").strip()
        if q:
            notes = notes.filter(Q(title__icontains=q) | Q(body__icontains=q))
        return paginate(self, request, notes, lambda n: note_dict(n, request.user))

    def post(self, request):
        data = NoteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        note = services.create_note(request.user, request=request, **data.validated_data)
        return Response(note_dict(note, request.user), status=201)


def get_note(request, pk) -> Note:
    """404 for a note of another organisation, exactly as if it did not exist."""
    note = services.visible_notes(request.user).filter(pk=pk).first()
    if note is None:
        raise Http404
    return note


class NoteView(PolicyAPIView):
    policy_actions = {"GET": "notes.read", "PATCH": "notes.update", "DELETE": "notes.delete"}

    def get(self, request, pk):
        return Response(note_dict(get_note(request, pk), request.user))

    def patch(self, request, pk):
        note = get_note(request, pk)
        data = NoteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        note = services.update_note(request.user, note, data.validated_data, request)
        return Response(note_dict(note, request.user))

    def delete(self, request, pk):
        services.delete_note(request.user, get_note(request, pk), request)
        return Response(status=204)


class NoteAttachmentView(PolicyAPIView):
    """Whoever may read the note may download its file."""

    policy_action = "notes.read"

    def get(self, request, pk):
        note = get_note(request, pk)
        if note.attachment is None:
            raise Http404
        audit(request, "files.downloaded", target=note.attachment)
        return download_response(note.attachment)
