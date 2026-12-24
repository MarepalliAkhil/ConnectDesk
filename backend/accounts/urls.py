from django.urls import path

from . import views

urlpatterns = [
    path("profile", views.ProfileView.as_view(), name="profile"),
    path("profile/password", views.PasswordChangeView.as_view(), name="profile-password"),
    path("profile/notifications", views.NotificationPrefsView.as_view(), name="profile-notifications"),
]
