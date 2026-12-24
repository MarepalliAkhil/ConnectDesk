from django.urls import path

from . import views

urlpatterns = [
    path("files", views.FileUploadView.as_view(), name="files"),
    path("files/<uuid:pk>", views.FileView.as_view(), name="file"),
]
