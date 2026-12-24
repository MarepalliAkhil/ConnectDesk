"""The public side: the contact form and the chat widget. Visitors have no account and send no cookie, so
these views do not read one (a page of another website may show the widget). What protects them: a rate
limit per address, the hidden field and the minimum time of core/contact.py, and for a chat the secret its
first message was answered with."""

from django.conf import settings
from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response

from core.audit import audit
from core.contact import PostOnlyThrottle, looks_automated
from core.product import get_product
from core.views import PolicyAPIView
from notifications.services import issue_ticket_for
from teams import services as teams
from teams.models import DeskSettings

from . import services
from .canned import plain


def find_desk(key: str) -> DeskSettings:
    """The business a public page is for: the one its address names, else the first demo business, else the
    only one there is."""
    from demo.safety import demo_orgs
    from orgs.models import Organisation

    if key:
        row = DeskSettings.everything.select_related("org").filter(public_key=key).first()
        if row is None:
            raise Http404
        return row
    org = demo_orgs().order_by("created_at").first() if settings.DEMO_MODE else None
    if org is None:
        only = list(Organisation.objects.all()[:2])
        org = only[0] if len(only) == 1 else None
    if org is None:
        raise Http404
    return teams.desk_settings(org)


class PublicView(PolicyAPIView):
    authentication_classes = []
    enforce_csrf = False  # nothing here acts with a cookie's rights
    throttle_classes = [PostOnlyThrottle]


class VisitorSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=80)
    email = serializers.EmailField(max_length=254)
    message = serializers.CharField(min_length=2, max_length=2000)
    team = serializers.UUIDField(required=False, allow_null=True)

    def validate_name(self, value):
        return plain(value)


class FormSerializer(VisitorSerializer):
    subject = serializers.CharField(min_length=3, max_length=120)
    message = serializers.CharField(min_length=10, max_length=5000)

    def validate_subject(self, value):
        return plain(value)


class TextSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=2000)


class DeskView(PublicView):
    policy_action = "public.desk"
    throttle_classes = []

    def get(self, request):
        desk = find_desk(request.query_params.get("desk", ""))
        return Response(
            {
                "name": desk.org.name,
                "greeting": desk.greeting,
                "teams": [{"id": str(t.pk), "name": t.name} for t in teams.teams(desk.org)],
                "product": get_product()["name"],
            }
        )


def _visitor(request, serializer_class):
    """(desk, clean values, team). The desk is checked first, so a wrong address answers 404."""
    desk = find_desk(str(request.data.get("desk") or ""))
    data = serializer_class(data=request.data)
    data.is_valid(raise_exception=True)
    values = dict(data.validated_data)
    chosen = values.pop("team", None)
    return desk, values, teams.get_team(desk.org, chosen) if chosen else None


class ContactFormView(PublicView):
    policy_action = "public.contact"
    throttle_scope = "public_contact"
    thanks = "Thank you. We received your message and will answer by email."

    def post(self, request):
        from tickets.services import ticket_from_form

        if looks_automated(request.data):
            # The same answer as a success, so automated senders learn nothing. Nothing is stored.
            audit(request, "public.blocked", form="contact")
            return Response({"detail": self.thanks}, status=202)
        desk, values, team = _visitor(request, FormSerializer)
        ticket_from_form(desk.org, team=team, **values)
        return Response({"detail": self.thanks}, status=202)


class ChatStartThrottle(PostOnlyThrottle):
    """Opening a chat is limited more tightly than writing in it."""

    def allow_request(self, request, view):
        opening = not request.headers.get("X-Chat-Token")
        view.throttle_scope = "public_chat_start" if opening else "public_chat_message"
        return super().allow_request(request, view)


def _my_chat(request):
    conversation = services.chat_for(request.headers.get("X-Chat-Token", ""))
    if conversation is None:
        raise Http404
    return conversation


class ChatView(PublicView):
    """POST without a token opens a chat and answers with its token; with the X-Chat-Token header, GET
    reads the chat and POST writes in it."""

    policy_action = "public.chat"
    throttle_classes = [ChatStartThrottle]

    def get(self, request):
        return Response(self.chat_dict(_my_chat(request)))

    def post(self, request):
        if request.headers.get("X-Chat-Token"):
            conversation = _my_chat(request)
            data = TextSerializer(data=request.data)
            data.is_valid(raise_exception=True)
            if services.chat_is_over(conversation):
                return Response({"detail": "This chat has ended. Start a new one."}, status=409)
            message = services.receive(conversation, data.validated_data["body"])
            return Response(services.visitor_message(message), status=201)
        if looks_automated(request.data):
            audit(request, "public.blocked", form="chat")
            return Response({"detail": "Thank you. We will answer soon."}, status=202)
        desk, values, team = _visitor(request, VisitorSerializer)
        conversation, secret = services.start_chat(desk.org, team=team, **values)
        return Response({"token": secret, **self.chat_dict(conversation)}, status=201)

    @staticmethod
    def chat_dict(conversation) -> dict:
        return {
            "business": conversation.org.name,
            "ended": services.chat_is_over(conversation),
            "messages": [services.visitor_message(m) for m in services.customer_messages(conversation)],
        }


class ChatSocketView(PublicView):
    """A single-use ticket for the WebSocket, for this one chat only."""

    policy_action = "public.chat"
    throttle_scope = "public_chat_message"

    def post(self, request):
        return Response({"ticket": issue_ticket_for([services.chat_group(_my_chat(request))])})
