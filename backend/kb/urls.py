from django.urls import path

from . import views

urlpatterns = [
    path("kb", views.ArticleListView.as_view(), name="kb"),
    path("kb/suggest", views.SuggestArticleView.as_view(), name="kb-suggest"),
    path("kb/<uuid:pk>", views.ArticleView.as_view(), name="kb-article"),
    path("public/help", views.HelpListView.as_view(), name="public-help"),
    path("public/help/<slug:slug>", views.HelpArticleView.as_view(), name="public-help-article"),
]
