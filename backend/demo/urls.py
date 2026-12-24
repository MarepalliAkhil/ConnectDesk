from django.urls import path

from . import views

urlpatterns = [
    path("demo/config", views.DemoConfigView.as_view(), name="demo-config"),
    path("platform/demo-data", views.DemoDataView.as_view(), name="demo-data"),
]
