from django.urls import path

from .contact import ContactView
from .views import AuditListView, DashboardView, NightlyView, PingView, TickView

urlpatterns = [
    path("ping", PingView.as_view(), name="ping"),
    path("contact", ContactView.as_view(), name="contact"),
    path("dashboard", DashboardView.as_view(), name="dashboard"),
    path("audit", AuditListView.as_view(), name="audit"),
    path("internal/tick", TickView.as_view(), name="internal-tick"),
    path("internal/nightly", NightlyView.as_view(), name="internal-nightly"),
]
