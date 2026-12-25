"""Splitting articles into chunks, indexing them, and finding the ones that answer a text.

There is no vector database in LaunchPad, so this is keyword search with ranking: Postgres full text
(English stemming, title weighted above headings above text), the words of the question joined with OR,
then ranked with ts_rank. `coverage` says how many of the question's words an article has, which is what
the rest of the app uses to decide whether an article really answers something."""

import re
from dataclasses import dataclass

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db.models import F, OuterRef, Subquery, Value

from .models import Article, Chunk, Status, Visibility

HEADING_RE = re.compile(r"^#{1,6}\s+(.+)$", re.M)
WORD_RE = re.compile(r"[a-z0-9]+")
CHUNK_CHARS = 700
STOP = set(
    """a about above after again against all am an and any are as at be because been before being below
    between both but by can cannot could did do does doing down during each few for from further had has have
    having he her here hers him his how i if in into is it its itself just me more most my no nor not now of
    off on once only or other our ours out over own same she should so some such than that the their them
    then there these they this those through to too under until up very was we were what when where which
    while who whom why will with would you your yours hello hi dear thanks thank please regards team ok okay
    also get got still one two since today yesterday morning evening week month day days time help need want
    know tell like make made really much many way thing things back keep keeps going able sure yes""".split()
)


def words(text: str) -> list[str]:
    return WORD_RE.findall((text or "").lower())


def keywords(text: str, limit: int = 12) -> list[str]:
    """The content words of a text, most frequent first, at most `limit`."""
    counts: dict[str, int] = {}
    for w in words(text):
        if len(w) >= 3 and w not in STOP and not w.isdigit():
            counts[w] = counts.get(w, 0) + 1
    return [w for w, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))][:limit]


def split(body: str) -> list[tuple[str, str]]:
    """(heading, text) pieces: one per markdown heading, long sections cut at paragraphs."""
    parts, heading, start = [], "", 0
    for match in HEADING_RE.finditer(body):
        parts.append((heading, body[start : match.start()]))
        heading, start = match.group(1).strip(), match.end()
    parts.append((heading, body[start:]))
    out = []
    for head, text in parts:
        piece = ""
        for para in re.split(r"\n\s*\n", text.strip()):
            if piece and len(piece) + len(para) > CHUNK_CHARS:
                out.append((head, piece.strip()))
                piece = ""
            piece = f"{piece}\n\n{para}" if piece else para
        if piece.strip():
            out.append((head, piece.strip()))
    return out or [("", body.strip() or "(empty)")]


def index(article: Article) -> None:
    """Rebuild the chunks of one article and their search vectors."""
    rows = Chunk.objects.for_org(article.org)
    rows.filter(article=article).delete()
    rows.bulk_create(
        [
            Chunk(org=article.org, article=article, position=i, heading=h[:160], text=t)
            for i, (h, t) in enumerate(split(article.body))
        ]
    )
    rows.filter(article=article).update(
        search=SearchVector(Value(article.title), weight="A", config="english")
        + SearchVector("heading", weight="B", config="english")
        + SearchVector("text", weight="C", config="english")
    )


def index_many(org, articles: list[Article]) -> None:
    """The same as index() for many articles at once, in a handful of queries (the demo seed)."""
    rows = Chunk.objects.for_org(org)
    rows.filter(article__in=articles).delete()
    rows.bulk_create(
        [
            Chunk(org=org, article=a, position=i, heading=h[:160], text=t)
            for a in articles
            for i, (h, t) in enumerate(split(a.body))
        ],
        batch_size=500,
    )
    title = Subquery(Article.objects.for_org(org).filter(pk=OuterRef("article_id")).values("title")[:1])
    rows.filter(article__in=articles).update(
        search=SearchVector(title, weight="A", config="english")
        + SearchVector("heading", weight="B", config="english")
        + SearchVector("text", weight="C", config="english")
    )


@dataclass
class Hit:
    article: Article
    heading: str
    text: str  # the best chunk
    rank: float
    coverage: float  # share of the question's keywords that the article contains

    def as_dict(self) -> dict:
        return {
            "id": str(self.article.pk),
            "title": self.article.title,
            "slug": self.article.slug,
            "public": self.article.is_public,
            "heading": self.heading,
            "excerpt": self.text[:280],
            "score": round(self.rank, 4),
            "coverage": round(self.coverage, 2),
        }


def find(
    org, text: str, *, public_only: bool = False, published_only: bool = True, limit: int = 5
) -> list[Hit]:
    """Articles that answer `text`, best first, one hit per article."""
    terms = keywords(text, 12)
    if not terms:
        return []
    query = SearchQuery(" | ".join(f"{t}:*" for t in terms), search_type="raw", config="english")
    rows = Chunk.objects.for_org(org).filter(search=query).select_related("article")
    if published_only or public_only:
        rows = rows.filter(article__status=Status.PUBLISHED)
    if public_only:
        rows = rows.filter(article__visibility=Visibility.PUBLIC)
    rows = rows.annotate(rank=SearchRank(F("search"), query)).order_by("-rank", "article__title", "position")
    best: dict = {}
    for chunk in rows[:60]:
        if chunk.article_id not in best:
            best[chunk.article_id] = chunk
        if len(best) >= limit:
            break
    hits = []
    for chunk in best.values():
        article_words = set(words(f"{chunk.article.title} {chunk.article.body}"))
        covered = sum(1 for t in terms if any(w.startswith(t[:5]) for w in article_words))
        hits.append(Hit(chunk.article, chunk.heading, chunk.text, float(chunk.rank), covered / len(terms)))
    return sorted(hits, key=lambda h: (-(h.rank * (0.5 + h.coverage)), h.article.title))
