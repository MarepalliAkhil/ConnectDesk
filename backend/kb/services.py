"""Rules for articles: who sees which, saving (and indexing), and drafts made from solved tickets."""

import re

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from rest_framework.exceptions import ValidationError

from core.audit import audit
from core.policy import can

from . import search
from .models import Article, Status, Visibility

MAX_BODY = 20_000


def editor(user) -> bool:
    return can(user, "kb.manage")


def visible_articles(user):
    """Editors see drafts too; everybody else at work sees what is published, internal or public."""
    rows = Article.objects.for_org(user.org)
    return rows if editor(user) else rows.filter(status=Status.PUBLISHED)


def public_articles(org):
    return Article.objects.for_org(org).filter(status=Status.PUBLISHED, visibility=Visibility.PUBLIC)


def _slug(org, title: str, exclude=None) -> str:
    base = slugify(title)[:150] or "article"
    slug, n = base, 2
    rows = Article.objects.for_org(org)
    if exclude is not None:
        rows = rows.exclude(pk=exclude.pk)
    while rows.filter(slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def clean_tags(tags) -> list[str]:
    if not isinstance(tags, list) or any(not isinstance(t, str) for t in tags):
        raise ValidationError({"tags": "Give a list of words."})
    out = []
    for tag in tags:
        tag = re.sub(r"[^a-z0-9 -]", "", tag.lower()).strip()[:30]
        if tag and tag not in out:
            out.append(tag)
    return out[:10]


@transaction.atomic
def save_article(user, article: Article | None, values: dict, request=None) -> Article:
    org = user.org
    new = article is None
    article = article or Article(org=org, author=user)
    for name in ("title", "body", "category", "status", "visibility"):
        if name in values:
            setattr(article, name, str(values[name]).strip())
    if "tags" in values:
        article.tags = clean_tags(values["tags"])
    if "source_ticket" in values:
        article.source_ticket = values["source_ticket"]
    errors = {}
    if not 3 <= len(article.title) <= 160:
        errors["title"] = "Use 3 to 160 characters."
    if not article.body or len(article.body) > MAX_BODY:
        errors["body"] = f"Write the article, at most {MAX_BODY} characters."
    if article.status not in Status.values:
        errors["status"] = "Draft or published."
    if article.visibility not in Visibility.values:
        errors["visibility"] = "Internal or public."
    if errors:
        raise ValidationError(errors)
    if new or "title" in values:
        article.slug = _slug(org, article.title, exclude=None if new else article)
    if article.status == Status.PUBLISHED and article.published_at is None:
        article.published_at = timezone.now()
    article.save()
    search.index(article)
    audit(request, "kb.created" if new else "kb.updated", actor=user, target=article, status=article.status)
    return article


# ---------------------------------------------------------------- drafts from tickets
def draft_from_ticket(ticket, user=None) -> dict:
    """A first draft of an article from a solved ticket: the problem in the customer's words, the answer
    the team gave, with personal details taken out. The model may rewrite it; a person always reviews it,
    and it is saved as an internal draft."""
    from ai.safety import redact
    from inbox.models import MessageKind

    conversation = ticket.conversation
    messages = list(conversation.messages.exclude(kind=MessageKind.NOTE).order_by("created_at"))
    asked = [m.body for m in messages if m.kind == MessageKind.INCOMING]
    answered = [m.body for m in messages if m.kind == MessageKind.OUTGOING]
    names = [n for n in (ticket.contact.name or "").split() if len(n) > 2]

    def scrub(text: str) -> str:
        text = redact(text)
        for name in names:
            text = re.sub(rf"\b{re.escape(name)}\b", "the customer", text)
        lines = [
            ln for ln in text.splitlines() if not re.match(r"^\s*(hi|hello|dear|thanks|regards)\b", ln, re.I)
        ]
        return "\n".join(lines).strip()

    problem = scrub(asked[0]) if asked else "[describe the problem]"
    answer = scrub(answered[-1]) if answered else "[write the solution]"
    title = re.sub(r"^(re|fwd?):\s*", "", ticket.subject, flags=re.I).strip().rstrip("?.!")
    rules = {
        "title": f"{title[:1].upper()}{title[1:]}"[:160] or "New article",
        "body": f"## The problem\n\n{problem}\n\n## What to do\n\n{answer}\n\n## Check before publishing\n\n"
        "[confirm the steps are right for every customer, and remove anything about one person]",
        "category": "",
    }
    from deskai import llm

    made = llm.ask(
        ticket.org,
        "kb",
        task="kb_draft",
        instructions='Write a help article from this solved ticket. Answer JSON: {"title": str, "body": '
        "markdown str}. Keep only the general problem and steps; never personal details, prices or dates "
        "that are not in the ticket. Use [confirm ...] for anything you are unsure of.",
        data=[
            ("ticket subject", ticket.subject),
            ("customer", "\n".join(asked[:2])),
            ("team", "\n".join(answered[-2:])),
        ],
        user=user,
    )
    if (
        made
        and isinstance(made.get("title"), str)
        and isinstance(made.get("body"), str)
        and made["body"].strip()
    ):
        sources = [ticket.subject, *asked, *answered]
        if llm.numbers_ok(made["body"] + " " + made["title"], sources):
            return {
                "title": made["title"].strip()[:160],
                "body": scrub(made["body"])[:MAX_BODY],
                "category": "",
                "source": "ai",
            }
    return {**rules, "source": "rules"}
