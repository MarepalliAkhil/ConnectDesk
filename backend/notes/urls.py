from django.urls import path

from . import views

urlpatterns = [
    path("notes", views.NoteListView.as_view(), name="notes"),
    path("notes/<uuid:pk>", views.NoteView.as_view(), name="note"),
    path("notes/<uuid:pk>/attachment", views.NoteAttachmentView.as_view(), name="note-attachment"),
]
