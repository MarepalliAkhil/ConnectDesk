from django.urls import path

from . import views

urlpatterns = [
    path("org", views.OrgView.as_view(), name="org"),
    path("org/switch", views.OrgSwitchView.as_view(), name="org-switch"),
    path("members", views.MemberListView.as_view(), name="members"),
    path("members/<uuid:pk>", views.MemberView.as_view(), name="member"),
    path("invites", views.InviteListView.as_view(), name="invites"),
    path("invites/<uuid:pk>", views.InviteView.as_view(), name="invite"),
]
