from django.urls import path

from . import views

urlpatterns = [
    path("ai/status", views.StatusView.as_view(), name="ai-status"),
    path("ai/chat", views.ChatView.as_view(), name="ai-chat"),
    path("ai/consent", views.ConsentView.as_view(), name="ai-consent"),
    path("ai/memory", views.MemoryView.as_view(), name="ai-memory"),
    path("ai/proposals", views.ProposalListView.as_view(), name="ai-proposals"),
    path("ai/proposals/<uuid:pk>/confirm", views.ProposalConfirmView.as_view(), name="ai-proposal-confirm"),
    path("ai/proposals/<uuid:pk>/cancel", views.ProposalCancelView.as_view(), name="ai-proposal-cancel"),
    path("ai/settings", views.SettingsView.as_view(), name="ai-settings"),
    path("ai/usage", views.UsageView.as_view(), name="ai-usage"),
]
