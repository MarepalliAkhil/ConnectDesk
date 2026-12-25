"""Desk AI demo data: categories, a spike of one problem today, triage history, a QA scorecard with scored
calls, the objection playbook, lead scores and coaching, and the history behind the Insights page (AI
usage and what people did with suggestions). Invented, like everything in the demo."""

import random
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from ai.models import AICall
from calls.models import Call
from contacts.models import Contact
from inbox.models import Conversation, Message, MessageKind
from teams.services import teams

from . import coaching, qa, triage
from .config import BUSINESS_CATEGORIES, category_rows, get_settings, remembered
from .models import (
    CallCoaching,
    Objection,
    QAReview,
    Scorecard,
    Suggestion,
    SuggestionStatus,
    Triage,
    TriageStatus,
)

# Today's spike: the same problem from several customers this morning.
SPIKE = {
    "bluekite": (
        "Router not connecting",
        [
            "My router is not connecting since 8 am. The internet light is red.",
            "Router not connecting at all today, red light. Please help.",
            "Hi, router not connecting after the storm. I restarted it twice.",
            "The router is not connecting and I have a meeting at 11.",
            "Router not connecting. Is there an outage in our area?",
            "Since this morning my router is not connecting to the internet.",
            "Router not connecting, lights blinking red. Again!",
        ],
    ),
    "marigold": (
        "Pressure cooker lid not sealing",
        [
            "The pressure cooker lid is not sealing, steam comes out from the side.",
            "Pressure cooker lid not sealing properly since the first use.",
            "Hello, the lid of my new pressure cooker is not sealing. What should I do?",
            "My pressure cooker lid is not sealing and the whistle does not blow.",
            "Pressure cooker lid not sealing, is the gasket the wrong size?",
        ],
    ),
}
EXTRA = sum(len(lines) for _, lines in SPIKE.values())  # conversations added to the demo (tests count them)
FEEDBACK = [
    "Good greeting and a clear next step. Remember to confirm the account before you look at payments.",
    "Kind and quick. Close by asking whether there is anything else.",
    "The customer was upset: acknowledge it before the technical part.",
    "Well done: checked identity, solved it and closed politely.",
]
DEMO_PRICE_PER_1K_TOKENS = Decimal("0.02")  # an example price for the demo's usage history only


def _spike(ctx, now) -> None:
    subject, lines = SPIKE[ctx.business]
    contacts = list(Contact.objects.for_org(ctx.org).order_by("created_at"))
    team = teams(ctx.org).filter(name="Support").first()
    made = Conversation.objects.for_org(ctx.org).bulk_create(
        [
            Conversation(
                org=ctx.org,
                contact=contacts[(7 * i + 3) % len(contacts)],
                channel="chat" if i % 2 else "email",
                subject=subject,
                team=team,
                created_at=now - timedelta(minutes=25 + 37 * i),
                last_message_at=now - timedelta(minutes=25 + 37 * i),
                preview=body[:160],
                unread=True,
            )
            for i, body in enumerate(lines)
        ]
    )
    Message.objects.for_org(ctx.org).bulk_create(
        [
            Message(
                org=ctx.org,
                conversation=c,
                kind=MessageKind.INCOMING,
                body=body,
                created_at=c.last_message_at,
            )
            for c, body in zip(made, lines, strict=True)
        ]
    )


def _triage(ctx, now) -> None:
    """Every conversation gets its suggestion; those older than a day were confirmed by the agent."""
    agent = ctx.users["agent"]
    rows, done = [], []
    for c in Conversation.objects.for_org(ctx.org).select_related("contact", "org").order_by("created_at"):
        row = triage.run(c)
        if row is None:
            continue
        row.created_at = c.created_at
        if c.created_at < now - timedelta(days=1):
            row.status, row.decided_by = TriageStatus.CONFIRMED, agent
            row.decided_at, row.applied = c.created_at + timedelta(hours=1), ["category", "tags"]
            c.category = row.category
            done.append(c)
        rows.append(row)
    fields = ["created_at", "status", "decided_by", "decided_at", "applied"]
    Triage.objects.for_org(ctx.org).bulk_update(rows, fields, batch_size=200)
    Conversation.objects.for_org(ctx.org).bulk_update(done, ["category"], batch_size=200)


def _qa(ctx, now) -> None:
    Scorecard.objects.for_org(ctx.org).create(items=qa.DEFAULT_ITEMS, updated_by=ctx.users["supervisor"])
    calls = list(
        Call.objects.for_org(ctx.org)
        .filter(status="ended")
        .exclude(answered_at=None)
        .exclude(agent=None)
        .exclude(transcript=[])
        .filter(direction="incoming")
        .order_by("-created_at")[:14]
    )
    boss = ctx.users["supervisor"]
    reviews = []
    for i, call in enumerate(calls):
        review = qa.prescore(boss, call)
        review.created_at = call.created_at + timedelta(hours=1)
        reviews.append(review)
        if i % 4 == 3:
            continue  # a few are left for the supervisor to review
        scores = dict(review.scores)
        if i % 5 == 1 and "closing" in scores:
            scores["closing"] = min(2, scores["closing"] + 1)  # the supervisor disagreed with one item
        review.scores, review.total = scores, qa.total(review.items, scores)
        review.feedback, review.status, review.finalised_by = FEEDBACK[i % len(FEEDBACK)], "final", boss
        review.finalised_at = min(call.created_at + timedelta(hours=3), now)
    fields = ["scores", "total", "feedback", "status", "finalised_by", "finalised_at", "created_at"]
    QAReview.objects.for_org(ctx.org).bulk_update(reviews, fields)


def _sales(ctx) -> None:
    from sales.models import Attempt, Lead

    Objection.objects.for_org(ctx.org).bulk_create(
        [
            Objection(
                org=ctx.org,
                key=key,
                label=label,
                keywords=[w.strip() for w in words.split(",")],
                response=response,
                position=i,
            )
            for i, (key, label, words, response) in enumerate(coaching.PLAYBOOK)
        ]
    )
    # What coaching.analyse does after each outcome, written in one go.
    rows = []
    for attempt in (
        Attempt.objects.for_org(ctx.org)
        .exclude(outcome="")
        .exclude(call__answered_at=None)
        .select_related("call", "lead", "rep", "org")
    ):
        lines = coaching.caller_lines(attempt) + ([attempt.notes] if attempt.notes else [])
        found = coaching.detect(ctx.org, lines)
        rows.append(
            CallCoaching(
                org=ctx.org,
                attempt=attempt,
                objections=found,
                follow_up=coaching.follow_up_draft(attempt, found),
                source="rules",
            )
        )
    CallCoaching.objects.for_org(ctx.org).bulk_create(rows, batch_size=200)
    leads = list(Lead.objects.for_org(ctx.org).select_related("org").order_by("created_at"))
    for lead in leads:
        lead.score, lead.score_reasons = coaching.lead_score(lead)
    Lead.objects.for_org(ctx.org).bulk_update(leads, ["score", "score_reasons"], batch_size=200)


def _history(ctx, now) -> None:
    """Fourteen days of AI usage and three weeks of what people did with suggestions."""
    rng = random.Random(f"deskai-{ctx.business}")  # noqa: S311 - the same demo every time
    people = [ctx.users[r] for r in ("agent", "supervisor", "sales_rep")]
    calls = []
    for day in range(1, 15):
        for _ in range(rng.randint(18, 40)):
            feature = rng.choice(["assist", "assist", "assist", "triage", "triage", "qa", "coaching", "kb"])
            tokens_in, tokens_out = rng.randint(400, 1800), rng.randint(80, 400)
            outcome = rng.choices(["ok", "template", "error"], weights=[90, 8, 2])[0]
            cost = (Decimal(tokens_in + tokens_out) / 1000 * DEMO_PRICE_PER_1K_TOKENS).quantize(
                Decimal("0.0001")
            )
            calls.append(
                AICall(
                    org=ctx.org,
                    user=rng.choice(people),
                    role="agent",
                    agent=f"desk_{feature}",
                    provider="fake",
                    model="fake-chat",
                    tools=[feature],
                    outcome=outcome,
                    latency_ms=rng.randint(200, 2400),
                    input_tokens=tokens_in,
                    output_tokens=tokens_out,
                    cost=cost,
                    input_hash=f"demo-{ctx.business}-{day}-{len(calls)}",
                )
            )
    AICall.objects.for_org(ctx.org).bulk_create(calls)
    made = list(AICall.objects.for_org(ctx.org).filter(input_hash__startswith="demo-"))
    for row in made:  # created_at is set on insert, so the history gets its days afterwards
        day = int(row.input_hash.split("-")[2])
        row.created_at = now - timedelta(days=day, minutes=rng.randint(0, 600))
    AICall.objects.for_org(ctx.org).bulk_update(made, ["created_at"], batch_size=500)
    rates = {"assist": 0.58, "triage": 0.81, "qa": 0.67, "coaching": 0.49, "kb": 0.6}
    kinds = {
        "assist": ["reply", "wrap_up", "card:send_article"],
        "triage": ["triage"],
        "qa": ["prescore"],
        "coaching": ["follow_up"],
        "kb": ["card:kb_draft"],
    }
    rows = []
    for feature, rate in rates.items():
        for i in range(rng.randint(20, 45) if feature != "kb" else 6):
            accepted = rng.random() < rate
            at = now - timedelta(days=rng.randint(1, 21), minutes=rng.randint(0, 900))
            rows.append(
                Suggestion(
                    org=ctx.org,
                    feature=feature,
                    kind=kinds[feature][i % len(kinds[feature])],
                    user=rng.choice(people),
                    target=f"demo-{i}",
                    source="ai",
                    status=SuggestionStatus.ACCEPTED if accepted else SuggestionStatus.DISMISSED,
                    created_at=at,
                    decided_at=at + timedelta(minutes=2),
                )
            )
    Suggestion.objects.for_org(ctx.org).bulk_create(rows)


def seed(ctx) -> int:
    org = ctx.org
    if Scorecard.objects.for_org(org).exists():
        return Triage.objects.for_org(org).count()
    now = timezone.now()
    s = get_settings(org)
    s.categories = category_rows(BUSINESS_CATEGORIES[ctx.business])
    # The history is made by the rules, without asking a model: it is quick and costs nothing.
    s.provider, ready = "rules", s.provider
    s.save()
    with remembered():
        _spike(ctx, now)
        _triage(ctx, now)
        _qa(ctx, now)
        _sales(ctx)
        _history(ctx, now)
    s.provider = ready
    s.save(update_fields=["provider"])
    return Triage.objects.for_org(org).count()


def count(org) -> int:
    return Triage.objects.for_org(org).count()
