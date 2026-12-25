from django.urls import include, path

from core.views import RobotsView

urlpatterns = [
    path("robots.txt", RobotsView.as_view(), name="robots"),
    path("api/", include("core.urls")),
    path("api/auth/", include("accounts.urls_auth")),
    path("api/", include("accounts.urls")),
    path("api/", include("orgs.urls")),
    path("api/", include("files.urls")),
    path("api/", include("notifications.urls")),
    path("api/", include("ai.urls")),
    path("api/", include("demo.urls")),
    # Business modules (docs/ADDING_A_MODULE.md)
    path("api/", include("teams.urls")),
    path("api/", include("contacts.urls")),
    path("api/", include("inbox.urls")),
    path("api/", include("tickets.urls")),
    path("api/", include("calls.urls")),
    path("api/", include("sales.urls")),
    path("api/", include("kb.urls")),
    path("api/", include("deskai.urls")),
    path("api/", include("notes.urls")),
]
