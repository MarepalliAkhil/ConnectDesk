"""Knowledge base: articles, and the chunks they are searched by (Postgres full-text search)."""

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.utils import timezone

from orgs.scoping import OrgModel


class Status(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"


class Visibility(models.TextChoices):
    INTERNAL = "internal", "Internal: the team only"
    PUBLIC = "public", "Public: in the help centre"


class Article(OrgModel):
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180)
    body = models.TextField()  # markdown
    category = models.CharField(max_length=60, blank=True, default="")
    tags = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    visibility = models.CharField(max_length=10, choices=Visibility.choices, default=Visibility.INTERNAL)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # The ticket this article was drafted from, if any.
    source_ticket = models.ForeignKey(
        "tickets.Ticket", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta(OrgModel.Meta):
        ordering = ["title"]
        constraints = [models.UniqueConstraint(fields=["org", "slug"], name="uniq_article_slug")]

    def __str__(self) -> str:
        return self.title

    @property
    def is_public(self) -> bool:
        return self.status == Status.PUBLISHED and self.visibility == Visibility.PUBLIC


class Chunk(OrgModel):
    """A section of an article, the unit that search finds and that a suggested reply cites."""

    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="chunks")
    position = models.PositiveSmallIntegerField()
    heading = models.CharField(max_length=160, blank=True, default="")
    text = models.TextField()
    search = SearchVectorField(null=True)

    class Meta(OrgModel.Meta):
        ordering = ["article", "position"]
        indexes = [GinIndex(fields=["search"], name="kb_chunk_search")]
