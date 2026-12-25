"""25 help articles per demo business, indexed for search. Written in bulk: the first deployment seeds
over a remote database, where every query costs a round trip."""

from django.utils import timezone
from django.utils.text import slugify

from .demo_articles import ARTICLES
from .models import Article, Status
from .search import index_many


def seed(ctx) -> int:
    rows = ARTICLES[ctx.business]
    if Article.objects.for_org(ctx.org).exists():
        return len(rows)
    author, now = ctx.users["supervisor"], timezone.now()
    articles = Article.objects.for_org(ctx.org).bulk_create(
        [
            Article(
                org=ctx.org,
                author=author,
                title=title,
                slug=slugify(title)[:150],
                body=body,
                category=category,
                visibility=visibility,
                status=status,
                published_at=now if status == Status.PUBLISHED else None,
            )
            for title, category, visibility, status, body in rows
        ]
    )
    index_many(ctx.org, articles)
    return len(rows)


def count(org) -> int:
    return Article.objects.for_org(org).count()
