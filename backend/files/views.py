from django.http import Http404
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core.audit import audit
from core.views import PolicyAPIView
from demo.access import check_demo_upload

from .models import StoredFile
from .storage import download_response, file_dict, save_upload


class FileUploadView(PolicyAPIView):
    policy_action = "files.upload"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "upload"

    def post(self, request):
        upload = request.FILES.get("file")
        check_demo_upload(request.user, upload)
        stored = save_upload(request.user, upload)
        audit(request, "files.uploaded", target=stored, size=stored.size_bytes)
        return Response(file_dict(stored), status=201)


class FileView(PolicyAPIView):
    """Only the person who uploaded a file reaches it here. A module that attaches files to its records
    serves them itself, after its own check of who may see the record (notes.views.NoteAttachmentView)."""

    policy_actions = {"GET": "files.read", "DELETE": "files.delete"}

    def _own(self, request, pk) -> StoredFile:
        stored = StoredFile.objects.for_org(request.user.org).filter(pk=pk, owner=request.user).first()
        if stored is None:
            raise Http404
        return stored

    def get(self, request, pk):
        stored = self._own(request, pk)
        audit(request, "files.downloaded", target=stored)
        return download_response(stored)

    def delete(self, request, pk):
        stored = self._own(request, pk)
        audit(request, "files.deleted", target=stored)
        stored.delete()
        return Response(status=204)
