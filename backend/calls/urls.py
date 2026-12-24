from django.urls import path, re_path

from . import views

ACTIONS = "accept|decline|mute|hold|transfer|finish-transfer|cancel-transfer|end"
UUID = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"

urlpatterns = [
    path("phone/me", views.MyPhoneView.as_view(), name="phone-me"),
    path("phone/state", views.MyStateView.as_view(), name="phone-state"),
    path("phone/dial", views.DialView.as_view(), name="phone-dial"),
    path("phone/home", views.PhoneHomeView.as_view(), name="phone-home"),
    path("phone/calls", views.CallListView.as_view(), name="phone-calls"),
    path("phone/calls/<uuid:pk>", views.CallView.as_view(), name="phone-call"),
    path("phone/calls/<uuid:pk>/wrap-up", views.WrapUpView.as_view(), name="phone-wrap-up"),
    path("phone/calls/<uuid:pk>/reveal", views.RevealView.as_view(), name="phone-reveal"),
    re_path(
        rf"^phone/calls/(?P<pk>{UUID})/(?P<action>{ACTIONS})$",
        views.CallActionView.as_view(),
        name="phone-action",
    ),
    path("phone/callbacks", views.CallbackListView.as_view(), name="callbacks"),
    path("phone/callbacks/<uuid:pk>", views.CallbackView.as_view(), name="callback"),
    path("phone/wallboard", views.WallboardView.as_view(), name="wallboard"),
    path("phone/states", views.StateHistoryView.as_view(), name="phone-states"),
    path("phone/simulate", views.SimulateView.as_view(), name="simulate"),
    path("phone/simulate/<uuid:pk>", views.SimulatedCallerView.as_view(), name="simulated-caller"),
    path("phone/settings", views.CallSettingsView.as_view(), name="phone-settings"),
    path("phone/ivr", views.IvrView.as_view(), name="ivr"),
    path("dnc", views.DncListView.as_view(), name="dnc"),
    path("dnc/import", views.DncImportView.as_view(), name="dnc-import"),
    path("dnc/<uuid:pk>", views.DncView.as_view(), name="dnc-row"),
]
