from django.urls import path

from . import views

urlpatterns = [
    path("teams", views.TeamListView.as_view(), name="teams"),
    path("teams/<uuid:pk>", views.TeamView.as_view(), name="team"),
    path("desk/availability", views.AvailabilityView.as_view(), name="availability"),
]
