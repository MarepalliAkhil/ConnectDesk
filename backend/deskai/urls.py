from django.urls import path

from . import views

urlpatterns = [
    path(
        "desk-ai/assist/conversations/<uuid:pk>",
        views.ConversationAssistView.as_view(),
        name="assist-conversation",
    ),
    path("desk-ai/assist/calls/<uuid:pk>", views.CallAssistView.as_view(), name="assist-call"),
    path("desk-ai/cards", views.CardListView.as_view(), name="desk-cards"),
    path("desk-ai/cards/<uuid:pk>/confirm", views.CardConfirmView.as_view(), name="desk-card-confirm"),
    path("desk-ai/cards/<uuid:pk>/cancel", views.CardCancelView.as_view(), name="desk-card-cancel"),
    path("desk-ai/feedback", views.FeedbackView.as_view(), name="desk-feedback"),
    path("desk-ai/settings", views.SettingsView.as_view(), name="desk-ai-settings"),
    path("triage", views.TriageQueueView.as_view(), name="triage-queue"),
    path("triage/<uuid:pk>", views.TriageView.as_view(), name="triage"),
    path("qa/reviews", views.ReviewListView.as_view(), name="qa-reviews"),
    path("qa/reviews/<uuid:pk>", views.ReviewView.as_view(), name="qa-review"),
    path("qa/candidates", views.QACandidatesView.as_view(), name="qa-candidates"),
    path("qa/dashboard", views.QADashboardView.as_view(), name="qa-dashboard"),
    path("qa/scorecard", views.ScorecardView.as_view(), name="qa-scorecard"),
    path("sales/attempts/<uuid:pk>/coaching", views.CoachingView.as_view(), name="coaching"),
    path("sales/playbook", views.PlaybookView.as_view(), name="playbook"),
    path("insights", views.InsightsView.as_view(), name="insights"),
]
