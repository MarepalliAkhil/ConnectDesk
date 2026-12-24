from django.urls import path

from . import views

urlpatterns = [
    path("contacts", views.ContactListView.as_view(), name="contacts"),
    path("contacts/duplicates", views.DuplicatesView.as_view(), name="contact-duplicates"),
    path("contacts/<uuid:pk>", views.ContactView.as_view(), name="contact-record"),
    path("contacts/<uuid:pk>/notes", views.ContactNoteView.as_view(), name="contact-notes"),
    path("contacts/<uuid:pk>/merge", views.ContactMergeView.as_view(), name="contact-merge"),
    path("companies", views.CompanyListView.as_view(), name="companies"),
    path("companies/<uuid:pk>", views.CompanyView.as_view(), name="company"),
]
