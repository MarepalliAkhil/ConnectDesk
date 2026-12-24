from django.urls import path

from . import views

urlpatterns = [
    path("leads", views.LeadListView.as_view(), name="leads"),
    path("leads/import", views.LeadImportView.as_view(), name="lead-import"),
    path("leads/<uuid:pk>", views.LeadView.as_view(), name="lead"),
    path("leads/<uuid:pk>/call", views.LeadCallView.as_view(), name="lead-call"),
    path("campaigns", views.CampaignListView.as_view(), name="campaigns"),
    path("campaigns/<uuid:pk>", views.CampaignView.as_view(), name="campaign"),
    path("dialer", views.DialerView.as_view(), name="dialer"),
    path("dialer/next", views.DialerNextView.as_view(), name="dialer-next"),
    path("sales/attempts/<uuid:pk>/outcome", views.OutcomeView.as_view(), name="outcome"),
    path("follow-ups", views.FollowUpListView.as_view(), name="follow-ups"),
    path("follow-ups/<uuid:pk>", views.FollowUpView.as_view(), name="follow-up"),
    path("follow-ups/<uuid:pk>/call", views.FollowUpCallView.as_view(), name="follow-up-call"),
    path("sales/rules", views.RulesView.as_view(), name="sales-rules"),
    path("sales/performance", views.PerformanceView.as_view(), name="performance"),
    path("sales/home", views.SalesHomeView.as_view(), name="sales-home"),
]
