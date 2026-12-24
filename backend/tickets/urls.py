from django.urls import path

from . import views

urlpatterns = [
    path("tickets", views.TicketListView.as_view(), name="tickets"),
    path("tickets/<uuid:pk>", views.TicketView.as_view(), name="ticket"),
    path("tickets/<uuid:pk>/reply", views.TicketReplyView.as_view(), name="ticket-reply"),
    path("tickets/<uuid:pk>/notes", views.TicketNoteView.as_view(), name="ticket-notes"),
    path("tickets/<uuid:pk>/merge", views.TicketMergeView.as_view(), name="ticket-merge"),
    path("desk/home", views.HomeView.as_view(), name="desk-home"),
    path("desk/settings", views.SettingsView.as_view(), name="desk-settings"),
    path("public/survey", views.SurveyView.as_view(), name="public-survey"),
]
