"""Agent assist for one conversation or call: who the customer is, how they feel, what to answer and what
to do next. Everything here is a suggestion shown to the agent; nothing is sent or changed.

Grounding rules for suggested replies:
- only what the customer may read goes in: the customer's and the team's messages, never internal notes;
- only published public articles are cited, because the reply goes to the customer;
- every number must come from the conversation or a cited article (ai.safety.numbers_ok);
- a reply may promise money back, a discount or anything free only if a cited article says so;
- what nobody knows yet is written as [confirm ...] for the agent to fill in."""

import re
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from inbox.models import MessageKind
from inbox.services import customer_messages, ticket_of, visible_conversations
from kb import search

from . import feedback, llm, text
from .config import feature_on

TONES = ("friendly", "formal", "short")
COMMITMENTS = [
    "refund",
    "money back",
    "discount",
    "compensation",
    "waive",
    "waiver",
    "free of charge",
    "for free",
    "credit",
    "cashback",
    "guarantee",
    "reimburse",
]
PLACEHOLDER_RE = re.compile(r"\[confirm[^\]]*\]", re.I)
LIST_NUMBER_RE = re.compile(r"(?m)^\s*\d+[.)]\s+")
ASKS = [
    (["how much", "price", "cost", "charges", "fee"], "[confirm the price]"),
    (["refund", "money back"], "[confirm whether a refund applies]"),
    (["when", "what date", "which day", "by when", "how soon"], "[confirm the date]"),
    (["what time", "which time", "timing"], "[confirm the time]"),
    (["discount", "offer"], "[confirm the offer]"),
]
DONE = ("resolved", "closed")


def first_name(contact) -> str:
    return (contact.name or "").split()[0] if contact.name else ""


# ---------------------------------------------------------------- sentiment
def sentiment(conversation) -> dict:
    """The customer's mood in this conversation, the phrases behind it, and the risk of an escalation."""
    msgs = [m for m in customer_messages(conversation) if m.kind == MessageKind.INCOMING]
    recent = msgs[-3:]
    current = text.mood("\n".join(m.body for m in recent))
    phrases = []
    for m in reversed(recent):
        for phrase in text.mood(m.body).phrases:
            if phrase.startswith("shouting"):
                continue
            quote = text.excerpt(m.body, phrase)
            if quote not in [p["text"] for p in phrases]:
                phrases.append({"text": quote, "message": str(m.pk), "phrase": phrase})
    trend = [text.mood(m.body).label for m in msgs[-6:]]
    reasons, level = [], "low"
    ticket = ticket_of(conversation)
    others = (
        conversation.__class__.objects.for_org(conversation.org)
        .filter(contact=conversation.contact, created_at__gte=timezone.now() - timedelta(days=30))
        .exclude(pk=conversation.pk)
        .count()
    )
    breached = False
    if ticket and ticket.status not in DONE:
        from tickets import sla

        breached = sla.clock(ticket, sla.desk_for(ticket.org))["state"] == "breached"
    if current.label == "angry":
        level = "high"
        reasons.append("The customer sounds angry.")
    elif current.label == "frustrated":
        level = "medium"
        reasons.append("The customer sounds frustrated.")
        if others >= 2 or breached:
            level = "high"
    if others >= 2:
        reasons.append(f"Wrote {others} other times in 30 days.")
    if breached:
        reasons.append("The ticket is past its target.")
        level = "high" if level != "low" else "medium"
    if text.hits(
        " ".join(m.body for m in recent), ["lawyer", "consumer court", "social media", "twitter", "review"]
    ):
        level = "high"
        reasons.append("Mentions going public or legal steps.")
    return {
        "label": current.label,
        "phrases": phrases[:5],
        "trend": trend,
        "risk": {"level": level, "reasons": reasons},
    }


def sentiment_with_model(conversation, user=None) -> dict:
    base = sentiment(conversation)
    msgs = [m.body for m in customer_messages(conversation) if m.kind == MessageKind.INCOMING][-3:]
    answer = llm.ask(
        conversation.org,
        "assist",
        task="sentiment",
        instructions='Rate the customer\'s mood. Answer JSON: {"label": one of ["positive","neutral",'
        '"frustrated","angry"], "phrases": [short quotes from the customer that show it]}.',
        data=[("customer messages", "\n".join(msgs))],
        user=user,
        names=(conversation.contact.name or "").split(),
    )
    if not answer:
        return {**base, "source": "rules"}
    label, quotes = (
        answer.get("label"),
        answer.get("phrases") if isinstance(answer.get("phrases"), list) else [],
    )
    joined = "\n".join(msgs).lower()
    valid = [
        q for q in quotes if isinstance(q, str) and 3 <= len(q) <= 160 and q.lower().strip(" .\"'") in joined
    ]
    if label not in text.LABELS or (label in ("frustrated", "angry") and not valid):
        llm.rejected(conversation.org, user, "assist", "sentiment")
        return {**base, "source": "rules"}
    phrases = [{"text": q, "message": "", "phrase": q} for q in valid[:5]]
    risk = base["risk"]
    if label == "angry" and risk["level"] != "high":
        risk = {"level": "high", "reasons": ["The customer sounds angry.", *risk["reasons"]]}
    return {**base, "label": label, "phrases": phrases, "risk": risk, "source": "ai"}


# ---------------------------------------------------------------- summary
def _month(d) -> str:
    return d.strftime("%B %Y")


def facts(user, contact, conversation=None) -> list[dict]:
    """What the summary may say, each fact with its links. Only records this person may open."""
    from calls.views import visible_calls
    from tickets.services import visible_tickets

    out = []
    company = f", {contact.company.name}" if getattr(contact, "company", None) else ""
    out.append(
        {
            "text": f"{contact.name}{company}: a customer since {_month(contact.created_at)}.",
            "links": [{"label": contact.name, "to": f"/contacts/{contact.pk}"}],
        }
    )
    since = timezone.now() - timedelta(days=90)
    rows = visible_conversations(user).filter(contact=contact, created_at__gte=since, merged_into=None)
    if conversation is not None:
        rows = rows.exclude(pk=conversation.pk)
    rows = list(rows.order_by("-created_at")[:20])
    if rows:
        last = rows[0]
        word = "conversation" if len(rows) == 1 else "conversations"
        out.append(
            {
                "text": f"{len(rows)} other {word} in 90 days; the latest: “{last.subject}” "
                f"({last.get_channel_display().lower()}, {last.created_at:%d %b}).",
                "links": [{"label": last.subject, "to": f"/inbox/{last.pk}"}],
            }
        )
    else:
        out.append({"text": "No other conversations in 90 days.", "links": []})
    open_tickets = visible_tickets(user).filter(contact=contact, merged_into=None).exclude(status__in=DONE)
    if conversation is not None:
        open_tickets = open_tickets.exclude(conversation=conversation)
    open_tickets = list(open_tickets.order_by("-created_at")[:3])
    if open_tickets:
        out.append(
            {
                "text": "Open: " + "; ".join(f"{t.code} “{t.subject}”" for t in open_tickets) + ".",
                "links": [{"label": t.code, "to": f"/tickets/{t.pk}"} for t in open_tickets],
            }
        )
    else:
        out.append({"text": "No other open tickets.", "links": []})
    moods = []
    for c in [conversation, *rows[:4]] if conversation is not None else rows[:5]:
        last_in = c.messages.filter(kind=MessageKind.INCOMING).order_by("-created_at").first()
        if last_in:
            moods.append(text.mood(last_in.body).label)
    if moods:
        now, before = moods[0], [m for m in moods[1:]]
        trend = (
            "the same as before"
            if not before or all(m == now for m in before)
            else f"before: {', '.join(dict.fromkeys(before))}"
        )
        out.append({"text": f"Mood now: {now}; {trend}.", "links": []})
    call = visible_calls(user).filter(contact=contact, status="ended").order_by("-created_at").first()
    if call:
        what = call.get_disposition_display() or call.get_result_display()
        out.append(
            {
                "text": f"Last call on {call.created_at:%d %b}: {what.lower()}.",
                "links": [{"label": "Calls", "to": "/calls"}],
            }
        )
    return out[:5]


def summary(user, contact, conversation=None) -> dict:
    found = facts(user, contact, conversation)
    org = contact.org
    answer = llm.ask(
        org,
        "assist",
        task="summary",
        instructions="Summarise this customer for an agent in 3 to 5 short bullets. Answer JSON: "
        '{"bullets": [{"text": str, "facts": [numbers of the facts used]}]}. Use only these facts.',
        data=[("facts", "\n".join(f"{i + 1}. {f['text']}" for i, f in enumerate(found)))],
        user=user,
        names=(contact.name or "").split(),
    )
    if answer and isinstance(answer.get("bullets"), list):
        bullets = []
        for b in answer["bullets"][:5]:
            refs = (
                [i for i in (b.get("facts") or []) if isinstance(i, int) and 1 <= i <= len(found)]
                if isinstance(b, dict)
                else []
            )
            words = str(b.get("text", "")) if isinstance(b, dict) else ""
            if not words or not refs or not llm.numbers_ok(words, [found[i - 1]["text"] for i in refs]):
                bullets = []
                break
            links = [link for i in refs for link in found[i - 1]["links"]]
            bullets.append({"text": words.replace("[customer]", contact.name)[:240], "links": links})
        if 3 <= len(bullets) <= 5 or (bullets and len(bullets) == len(found)):
            return {"bullets": bullets, "source": "ai"}
        llm.rejected(org, user, "assist", "summary")
    return {"bullets": found, "source": "rules"}


# ---------------------------------------------------------------- suggested replies
def article_url(article) -> str:
    from teams.services import desk_settings

    return f"{settings.SITE_URL}/help/{article.slug}?desk={desk_settings(article.org).public_key}"


def steps_of(chunk_text: str, most: int = 3) -> list[str]:
    items = [
        re.sub(r"[*_`]", "", re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", ln)).strip()
        for ln in chunk_text.splitlines()
        if re.match(r"^\s*(?:[-*]|\d+[.)])\s+", ln)
    ]
    if not items:
        items = [s for s in text.sentences(re.sub(r"[#*_`]", "", chunk_text)) if len(s) > 15]
    return items[:most]


def _asks(customer: str) -> list[str]:
    low = customer.lower()
    return [mark for words, mark in ASKS if any(text.contains(low, w) for w in words)]


def _wrap(tone: str, first: str, body: str, upset: bool) -> str:
    sorry = (
        {
            "formal": "I am sorry for the trouble this has caused.",
            "friendly": "Sorry about this, I know it is annoying.",
            "short": "Sorry about this.",
        }[tone]
        if upset
        else ""
    )
    hello = {"formal": f"Dear {first or 'customer'},", "friendly": f"Hi {first or 'there'},", "short": ""}[
        tone
    ]
    bye = {"formal": "Kind regards,", "friendly": "Thanks!", "short": ""}[tone]
    parts = [p for p in (hello, sorry, body, bye) if p]
    return ("\n\n" if tone != "short" else " ").join(parts).strip()


def _cite(hit) -> dict:
    return {
        "id": str(hit.article.pk),
        "title": hit.article.title,
        "slug": hit.article.slug,
        "url": article_url(hit.article),
    }


def rule_replies(conversation, tone: str, hits, mood_label: str) -> list[dict]:
    first = first_name(conversation.contact)
    customer = "\n".join(m.body for m in customer_messages(conversation) if m.kind == MessageKind.INCOMING)
    upset = mood_label in ("frustrated", "angry")
    marks = _asks(customer)
    unknown = " ".join(marks)
    out = []
    useful = [h for h in hits if h.coverage >= 0.3]
    if useful:
        top = useful[0]
        steps = steps_of(top.text)
        listed = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
        if tone == "short":
            body = f"Please try this: {'; '.join(steps[:2])}. Guide: {article_url(top.article)}"
        else:
            body = (
                f"Here is what usually fixes it:\n{listed}\n\n"
                f"The full guide is here: {top.article.title}, {article_url(top.article)}"
            )
        if unknown:
            body += f"\n\n{unknown}"
        out.append({"text": _wrap(tone, first, body, upset), "cites": [_cite(top)]})
        check = (
            f"Our guide “{top.article.title}” covers this: {article_url(top.article)}. "
            "Could you try it and tell me whether it helps?"
        )
        out.append({"text": _wrap(tone, first, check, upset), "cites": [_cite(top)]})
        if len(useful) > 1:
            other = useful[1]
            body = (
                f"Two guides may help: {top.article.title} ({article_url(top.article)}) and "
                f"{other.article.title} ({article_url(other.article)})."
            )
            out.append({"text": _wrap(tone, first, body, upset), "cites": [_cite(top), _cite(other)]})
    if len(out) < 3:
        ask = (
            "Could you tell me a little more: when it started, and what you see on your side? "
            "Then I can look into it straight away."
        )
        if unknown:
            ask = f"I am checking this for you. {unknown}"
        out.append({"text": _wrap(tone, first, ask, upset), "cites": []})
    if len(out) < 2:
        out.append(
            {
                "text": _wrap(
                    tone,
                    first,
                    "Thank you for your patience. I will come back to you by [confirm the time].",
                    upset,
                ),
                "cites": [],
            }
        )
    return [{**o, "tone": tone, "placeholders": PLACEHOLDER_RE.findall(o["text"])} for o in out[:3]]


def reply_problem(reply: str, sources: list[str], cited_text: str) -> str | None:
    """Why a model's reply cannot be shown: an invented number, or a promise no cited article makes."""
    if not 10 <= len(reply) <= 1500:
        return "length"
    # The numbers of a numbered list ("1. Switch it off") are not figures; every other number must come
    # from the conversation or a cited article.
    if not llm.numbers_ok(LIST_NUMBER_RE.sub("", reply), sources):
        return "number"
    cited = cited_text.lower()
    for word in COMMITMENTS:
        if text.contains(reply.lower(), word) and not text.contains(cited, word):
            return "promise"
    return None


def replies(user, conversation, tone: str = "friendly") -> dict:
    tone = tone if tone in TONES else "friendly"
    visible = list(customer_messages(conversation))
    customer = [m.body for m in visible if m.kind == MessageKind.INCOMING]
    query = f"{conversation.subject}\n" + "\n".join(customer[-2:])
    hits = search.find(conversation.org, query, public_only=True, limit=3)
    mood_label = text.mood("\n".join(customer[-3:])).label
    rules = rule_replies(conversation, tone, hits, mood_label)
    thread = "\n".join(
        ("customer: " if m.kind == MessageKind.INCOMING else "agent: ") + m.body for m in visible[-8:]
    )
    answer = llm.ask(
        conversation.org,
        "assist",
        task="reply",
        instructions=f"Suggest 2 or 3 replies the agent could send, in a {tone} tone. Answer JSON: "
        '{"options": [{"text": str, "cites": [ids of the articles used]}]}. Use only the articles given; '
        "write [confirm ...] for anything not in them. Never promise refunds, discounts or dates.",
        data=[
            ("conversation", thread),
            *[(f"article {h.article.pk}", f"{h.article.title}\n{h.text}") for h in hits],
        ],
        user=user,
        names=(conversation.contact.name or "").split(),
    )
    options, source = rules, "rules"
    if answer and isinstance(answer.get("options"), list):
        by_id = {str(h.article.pk): h for h in hits}
        good, bad = [], 0
        for o in answer["options"][:3]:
            if not isinstance(o, dict) or not isinstance(o.get("text"), str):
                bad += 1
                continue
            cites = [c for c in (o.get("cites") or []) if isinstance(c, str)]
            if any(c not in by_id for c in cites):
                bad += 1
                continue
            reply = o["text"].replace("[customer]", first_name(conversation.contact) or "there").strip()
            cited_text = "\n".join(f"{by_id[c].article.title}\n{by_id[c].article.body}" for c in cites)
            if reply_problem(
                reply, [thread, cited_text, *[article_url(by_id[c].article) for c in cites]], cited_text
            ):
                bad += 1
                continue
            good.append(
                {
                    "text": reply,
                    "cites": [_cite(by_id[c]) for c in cites],
                    "tone": tone,
                    "placeholders": PLACEHOLDER_RE.findall(reply),
                }
            )
        if good:
            options, source = good, "ai"
        if bad:
            llm.rejected(conversation.org, user, "assist", "reply")
    return {
        "options": options,
        "source": source,
        "articles": [h.as_dict() for h in hits],
        "hits": hits,
        "mood": mood_label,
    }


# ---------------------------------------------------------------- next-best actions
def next_actions(user, conversation, mood: dict, hits, triage_row=None) -> list[dict]:
    """One-click suggestions. Clicking one only prepares a card (actions.py); confirming it does the work."""
    from core.policy import can

    from .config import get_settings

    out = []
    ticket = ticket_of(conversation)
    finished = ticket is not None and ticket.status in DONE
    if mood["risk"]["level"] == "high" and can(user, "deskai.cards"):
        out.append(
            {
                "kind": "notify_supervisor",
                "label": "Tell a supervisor",
                "reason": "Risk of escalation: " + " ".join(mood["risk"]["reasons"][:2]),
            }
        )
    s = get_settings(conversation.org)
    if (
        triage_row is not None
        and triage_row.team_id
        and triage_row.team_id != conversation.team_id
        and (triage_row.confidence or {}).get("team", 0) >= s.preselect_at
        and not finished
        and can(user, "tickets.update" if ticket else "inbox.update")
    ):
        out.append(
            {
                "kind": "set_team",
                "label": f"Escalate to {triage_row.team.name}",
                "team": str(triage_row.team_id),
                "reason": (triage_row.reasons or [""])[0],
            }
        )
    useful = [h for h in hits if h.coverage >= 0.4 and h.article.is_public]
    if useful and not finished and can(user, "tickets.reply" if ticket else "inbox.reply"):
        out.append(
            {
                "kind": "send_article",
                "label": f"Send article: {useful[0].article.title}",
                "article": str(useful[0].article.pk),
                "reason": f"It covers {round(useful[0].coverage * 100)}% of the customer's words.",
            }
        )
    customer_lines = conversation.messages.filter(kind=MessageKind.INCOMING).count()
    if (
        conversation.contact.phone
        and conversation.channel != "phone"
        and not finished
        and (mood["label"] in ("frustrated", "angry") or customer_lines >= 3)
        and can(user, "callbacks.update")
    ):
        out.append(
            {
                "kind": "offer_callback",
                "label": "Offer a callback",
                "reason": "Talking may settle this faster than writing.",
            }
        )
    if (
        triage_row is not None
        and triage_row.duplicate_id
        and ticket
        and not finished
        and can(user, "tickets.merge")
    ):
        dup = triage_row.duplicate
        if dup.merged_into_id is None and dup.pk != ticket.pk:
            out.append(
                {
                    "kind": "merge",
                    "label": f"Merge into {dup.code}",
                    "ticket": str(dup.pk),
                    "reason": triage_row.duplicate_reason,
                }
            )
    if finished and feature_on(conversation.org, "kb") and can(user, "kb.suggest"):
        out.append(
            {
                "kind": "kb_draft",
                "label": "Turn this into an article",
                "reason": "Solved tickets make good help articles.",
            }
        )
    return out


# ---------------------------------------------------------------- the whole panel
NOTICE = (
    "AI suggests, humans decide. Nothing is sent or changed until you choose it. Emails, phone and card "
    "numbers are removed before any text goes to an AI service."
)


def conversation_assist(user, conversation, tone: str = "friendly") -> dict:
    from .models import Triage

    mood = sentiment_with_model(conversation, user)
    made = replies(user, conversation, tone)
    hits = made.pop("hits")
    triage_row = (
        Triage.objects.for_org(conversation.org)
        .select_related("team", "duplicate")
        .filter(conversation=conversation)
        .first()
    )
    about = summary(user, conversation.contact, conversation)
    shown = feedback.shown_once(user, "assist", "reply", conversation.pk, made["source"])
    return {
        "notice": NOTICE,
        "model": llm.model_available(conversation.org),
        "summary": about,
        "sentiment": mood,
        "replies": {**made, "suggestion": str(shown.pk)},
        "actions": next_actions(user, conversation, mood, hits, triage_row),
    }


# ---------------------------------------------------------------- calls
DISPOSITION_WORDS = [
    ("wrong_number", ["wrong number", "who is this"]),
    ("escalated", ["supervisor", "manager", "escalate", "complaint"]),
    (
        "resolved",
        [
            "working now",
            "works now",
            "better already",
            "looks better",
            "fixed",
            "sending the second one back",
            "sending it back",
            "resolved",
            "that solves",
            "thank you for the help",
            "thanks for the help",
        ],
    ),
    (
        "follow_up",
        [
            "call you back",
            "will check",
            "send them by email",
            "have a look",
            "get back to you",
            "follow up",
            "send you the details",
            "later",
        ],
    ),
    ("sales", ["upgrade", "faster plan", "new connection", "pricing", "interested", "offer"]),
    ("information", ["how do i", "what time", "can you tell me", "information"]),
]


# While a simulated call is going on it has no transcript yet (calls/engine.py writes it at the end). The
# running summary reads the same sample, spread over a typical call, so it follows the call as it goes.
LIVE_CALL_SECONDS = 90


def call_lines(call, until: float | None = None) -> list[dict]:
    lines = call.transcript or []
    if not lines and call.status != "ended" and call.answered_at is not None:
        from calls import transcripts

        lines = transcripts.sample(call.team.name if call.team else "", LIVE_CALL_SECONDS, call.pk)
    return [ln for ln in lines if until is None or ln.get("at", 0) <= until]


def call_elapsed(call, now=None) -> float | None:
    if call.status == "ended":
        return None
    if call.answered_at is None:
        return 0
    return ((now or timezone.now()) - call.answered_at).total_seconds()


def wrap_up(call, lines) -> dict:
    said = " ".join(ln["text"] for ln in lines).lower()
    key, why = "information", "Nothing else stood out."
    for name, words in DISPOSITION_WORDS:
        found = [w for w in words if text.contains(said, w)]
        if found:
            key, why = name, f"The call mentions “{found[0]}”."
            break
    from calls.models import Disposition

    caller = [ln["text"] for ln in lines if ln["who"] == "caller"]
    agent = [ln["text"] for ln in lines if ln["who"] == "agent"]
    parts = []
    if caller:
        parts.append(f"Caller: {caller[0]}")
    if agent:
        parts.append(f"Agent: {agent[-1]}")
    parts.append(f"Result: {Disposition(key).label.lower()}.")
    return {
        "disposition": key,
        "disposition_label": Disposition(key).label,
        "notes": " ".join(parts)[:600],
        "reason": why,
    }


def call_assist(user, call) -> dict:
    lines = call_lines(call, call_elapsed(call))
    caller = [ln["text"] for ln in lines if ln["who"] == "caller"]
    agent = [ln["text"] for ln in lines if ln["who"] == "agent"]
    bullets = []
    if caller:
        bullets.append(f"The caller says: {caller[0]}")
    if agent:
        bullets.append(f"You said: {agent[-1]}")
    if len(caller) > 1:
        bullets.append(f"Latest from the caller: {caller[-1]}")
    source = "rules"
    org = call.org
    answer = (
        llm.ask(
            org,
            "assist",
            task="call_summary",
            instructions='Summarise this call so far in up to 3 bullets. Answer JSON: {"bullets": [str], '
            '"disposition": one of ["resolved","follow_up","escalated","information","sales",'
            '"wrong_number"], '
            '"notes": a short wrap-up note}.',
            data=[("sample transcript", "\n".join(f"{ln['who']}: {ln['text']}" for ln in lines))],
            user=user,
        )
        if lines
        else None
    )
    suggestion = wrap_up(call, lines)
    said = "\n".join(ln["text"] for ln in lines)
    if answer and isinstance(answer.get("bullets"), list):
        made = [str(b)[:200] for b in answer["bullets"][:3] if isinstance(b, str)]
        notes = answer.get("notes") if isinstance(answer.get("notes"), str) else ""
        from calls.models import Disposition

        if (
            made
            and answer.get("disposition") in Disposition.values
            and llm.numbers_ok(" ".join(made) + notes, [said])
        ):
            bullets, source = made, "ai"
            suggestion = {
                **suggestion,
                "disposition": answer["disposition"],
                "disposition_label": Disposition(answer["disposition"]).label,
                "notes": (notes or suggestion["notes"])[:600],
                "reason": "Suggested by the AI model.",
            }
        else:
            llm.rejected(org, user, "assist", "call_summary")
    mood = text.mood("\n".join(caller[-3:])) if caller else text.Mood()
    who = None
    if call.contact_id:
        who = summary(user, call.contact)
    shown = feedback.shown_once(user, "assist", "wrap_up", call.pk, source)
    return {
        "notice": NOTICE,
        "label": "Built from the sample transcript: nobody spoke in this simulated call.",
        "running": bullets,
        "lines": len(lines),
        "sentiment": {
            "label": mood.label,
            "phrases": [
                text.excerpt("\n".join(caller), p) for p in mood.phrases if not p.startswith("shouting")
            ][:3],
        },
        "wrap_up": {**suggestion, "suggestion": str(shown.pk)},
        "customer": who,
        "source": source,
    }
