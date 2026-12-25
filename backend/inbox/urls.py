from django.urls import path

from . import public, saved_views, views

urlpatterns = [
    path("inbox", views.ConversationListView.as_view(), name="inbox"),
    path("inbox/views", saved_views.SavedViewListView.as_view(), name="inbox-views"),
    path("inbox/views/<uuid:pk>", saved_views.SavedViewView.as_view(), name="inbox-view"),
    path("inbox/views/<uuid:pk>/share", saved_views.SavedViewShareView.as_view(), name="inbox-view-share"),
    path("inbox/receive-email", views.ReceiveEmailView.as_view(), name="receive-email"),
    path("inbox/<uuid:pk>", views.ConversationView.as_view(), name="conversation"),
    path("inbox/<uuid:pk>/reply", views.ReplyView.as_view(), name="conversation-reply"),
    path("inbox/<uuid:pk>/notes", views.NoteView.as_view(), name="conversation-notes"),
    path("calls", views.CallListView.as_view(), name="calls"),
    path("canned", views.CannedListView.as_view(), name="canned"),
    path("canned/<uuid:pk>", views.CannedView.as_view(), name="canned-response"),
    path("public/desk", public.DeskView.as_view(), name="public-desk"),
    path("public/contact", public.ContactFormView.as_view(), name="public-contact"),
    path("public/chat", public.ChatView.as_view(), name="public-chat"),
    path("public/chat/socket", public.ChatSocketView.as_view(), name="public-chat-socket"),
]
