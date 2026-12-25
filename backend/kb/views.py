"""Knowledge base endpoints: the team's (kb.read, kb.manage), and the public help centre."""

from django.http import Http404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core.views import PolicyAPIView
from inbox.public import PublicView, find_desk

from . import search, services
from .models import Article, Status, Visibility


def article_dict(a: Article, *, body: bool = False) -> dict:
    out = {
        "id": str(a.pk),
        "title": a.title,
        "slug": a.slug,
        "category": a.category,
        "tags": a.tags,
        "status": a.status,
        "visibility": a.visibility,
        "author": a.author.full_name if a.author else None,
        "source_ticket": {"id": str(a.source_ticket_id), "number": a.source_ticket.code}
        if a.source_ticket_id
        else None,
        "updated_at": a.updated_at.isoformat(),
        "published_at": a.published_at.isoformat() if a.published_at else None,
        "excerpt": a.body[:200],
    }
    if body:
        out["body"] = a.body
    return out


class ArticleSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=160)
    body = serializers.CharField(max_length=services.MAX_BODY)
    category = serializers.CharField(max_length=60, required=False, allow_blank=True)
    tags = serializers.ListField(child=serializers.CharField(max_length=30), required=False, max_length=10)
    status = serializers.ChoiceField(choices=Status.values, required=False)
    visibility = serializers.ChoiceField(choices=Visibility.values, required=False)


def get_article(request, pk) -> Article:
    row = (
        services.visible_articles(request.user)
        .select_related("author", "source_ticket")
        .filter(pk=pk)
        .first()
    )
    if row is None:
        raise Http404
    return row


class ArticleListView(PolicyAPIView):
    """?q= ranked search; else every article this person may read. ?status= ?visibility="""

    policy_actions = {"GET": "kb.read", "POST": "kb.manage"}

    def get(self, request):
        q = request.query_params.get("q", "").strip()[:200]
        rows = services.visible_articles(request.user).select_related("author", "source_ticket")
        for name in ("status", "visibility", "category"):
            if request.query_params.get(name):
                rows = rows.filter(**{name: request.query_params[name]})
        if q:
            hits = search.find(
                request.user.org, q, published_only=not services.editor(request.user), limit=20
            )
            ids = {str(h.article.pk) for h in hits}
            allowed = {str(pk) for pk in rows.values_list("pk", flat=True)}
            results = [
                {**article_dict(h.article), "match": h.as_dict()}
                for h in hits
                if str(h.article.pk) in ids & allowed
            ]
        else:
            results = [article_dict(a) for a in rows[:200]]
        return Response({"results": results, "count": len(results), "editor": services.editor(request.user)})

    def post(self, request):
        data = ArticleSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = services.save_article(request.user, None, data.validated_data, request)
        return Response(article_dict(row, body=True), status=201)


class ArticleView(PolicyAPIView):
    policy_actions = {"GET": "kb.read", "PATCH": "kb.manage"}

    def get(self, request, pk):
        return Response(article_dict(get_article(request, pk), body=True))

    def patch(self, request, pk):
        row = get_article(request, pk)
        data = ArticleSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        row = services.save_article(request.user, row, data.validated_data, request)
        return Response(article_dict(row, body=True))


class SuggestArticleView(PolicyAPIView):
    """POST {"ticket": id}: a card that saves a draft article made from this solved ticket."""

    policy_action = "kb.suggest"

    def post(self, request):
        from deskai.actions import create_card
        from deskai.config import feature_on
        from tickets.services import visible_tickets

        if not feature_on(request.user.org, "kb"):
            return Response({"detail": "Article drafts are switched off."}, status=400)
        pk = serializers.UUIDField().run_validation(str(request.data.get("ticket", "")))
        ticket = visible_tickets(request.user).filter(pk=pk).first()
        if ticket is None:
            raise Http404
        return Response(create_card(request.user, "kb_draft", ticket.conversation, request), status=201)


# ---------------------------------------------------------------- the public help centre
def public_dict(a: Article, *, body: bool = False) -> dict:
    out = {
        "title": a.title,
        "slug": a.slug,
        "category": a.category,
        "updated_at": a.updated_at.isoformat(),
        "excerpt": a.body[:200],
    }
    if body:
        out["body"] = a.body
    return out


class HelpListView(PublicView):
    """?desk=<key>&q=: published public articles of one business."""

    policy_action = "public.help"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public_help"

    def get(self, request):
        desk = find_desk(request.query_params.get("desk", ""))
        q = request.query_params.get("q", "").strip()[:200]
        if q:
            rows = [h.article for h in search.find(desk.org, q, public_only=True, limit=20)]
        else:
            rows = list(services.public_articles(desk.org)[:200])
        return Response({"name": desk.org.name, "results": [public_dict(a) for a in rows]})


class HelpArticleView(PublicView):
    policy_action = "public.help"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public_help"

    def get(self, request, slug):
        desk = find_desk(request.query_params.get("desk", ""))
        row = services.public_articles(desk.org).filter(slug=slug).first()
        if row is None:
            raise Http404
        return Response({"name": desk.org.name, **public_dict(row, body=True)})
