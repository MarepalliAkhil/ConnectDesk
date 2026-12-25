"""Quality assurance. A scorecard of weighted items; each call or chat gets a pre-score with evidence
(quotes of the agent's own lines); a supervisor changes what they disagree with and finalises it. Agents see
only their own final scores and feedback.

Evidence must be quoted from what the agent said: a line from the caller (or one planted by them) can never
earn the agent a point."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.audit import audit
from core.policy import in_scope

from . import llm, text
from .models import QAReview, ReviewStatus, Scorecard, Source

DEFAULT_ITEMS = [
    {"key": "greeting", "label": "Greeting", "weight": 15, "hint": "Says hello and who they are."},
    {
        "key": "identity",
        "label": "Identity check",
        "weight": 20,
        "hint": "Confirms who the customer is before account details.",
    },
    {
        "key": "empathy",
        "label": "Empathy",
        "weight": 20,
        "hint": "Acknowledges the problem and how it feels.",
    },
    {
        "key": "resolution",
        "label": "Resolution",
        "weight": 30,
        "hint": "Solves it, or says clearly what happens next.",
    },
    {
        "key": "closing",
        "label": "Closing",
        "weight": 15,
        "hint": "Checks for anything else and ends politely.",
    },
]
PHRASES = {
    "greeting": [
        "hello",
        "hi",
        "good morning",
        "good afternoon",
        "good evening",
        "welcome",
        "thank you for calling",
        "thanks for calling",
        "thanks for writing",
        "thank you for writing",
        "my name is",
        "this is",
    ],
    "identity": [
        "can you confirm",
        "could you confirm",
        "please confirm",
        "confirm your",
        "verify",
        "date of birth",
        "registered",
        "account number",
        "for security",
        "last four digits",
        "order number",
        "customer id",
    ],
    "empathy": [
        "sorry",
        "i understand",
        "apologi",
        "that must be",
        "i can imagine",
        "frustrating",
        "i see how",
        "thank you for your patience",
        "i know this is",
    ],
    "resolution": [
        "i have",
        "i've",
        "i am resetting",
        "resetting",
        "fixed",
        "sending",
        "i will send",
        "refunded",
        "booked",
        "scheduled",
        "arranged",
        "you will receive",
        "should work now",
        "i have raised",
        "i am sending",
        "i'll send",
    ],
    "closing": [
        "anything else",
        "is there anything",
        "have a good",
        "have a great",
        "have a nice",
        "bye",
        "thank you for your time",
        "take care",
        "glad i could help",
    ],
}
SCORES = (0, 1, 2)  # missed, partly, done


def scorecard(org) -> list[dict]:
    row = Scorecard.objects.for_org(org).first()
    return row.items if row and row.items else DEFAULT_ITEMS


def save_scorecard(user, items, request=None) -> list[dict]:
    if not isinstance(items, list) or not 1 <= len(items) <= 12:
        raise ValidationError({"items": "Give 1 to 12 items."})
    out, keys = [], set()
    for item in items:
        if not isinstance(item, dict):
            raise ValidationError({"items": "Each item needs a key, a label and a weight."})
        key = str(item.get("key", "")).strip().lower().replace(" ", "_")[:30]
        label = str(item.get("label", "")).strip()[:60]
        weight = item.get("weight")
        if not key or not label or key in keys:
            raise ValidationError({"items": "Each item needs its own key and a label."})
        if not isinstance(weight, int) or isinstance(weight, bool) or not 1 <= weight <= 100:
            raise ValidationError({"items": f"{label}: the weight is a whole number from 1 to 100."})
        keys.add(key)
        out.append({"key": key, "label": label, "weight": weight, "hint": str(item.get("hint", ""))[:160]})
    Scorecard.objects.for_org(user.org).update_or_create(defaults={"items": out, "updated_by": user})
    audit(request, "qa.scorecard_changed", actor=user, org=user.org, items=[i["key"] for i in out])
    return out


def lines_of(review_target) -> list[dict]:
    """[{"who": "agent"|"customer", "text"}] of a call's sample transcript or a chat's messages."""
    from calls.models import Call
    from inbox.models import MessageKind

    if isinstance(review_target, Call):
        return [
            {"who": "agent" if ln["who"] == "agent" else "customer", "text": ln["text"]}
            for ln in review_target.transcript or []
        ]
    rows = review_target.messages.filter(kind__in=[MessageKind.INCOMING, MessageKind.OUTGOING]).order_by(
        "created_at"
    )
    return [{"who": "agent" if m.kind == MessageKind.OUTGOING else "customer", "text": m.body} for m in rows]


def total(items: list[dict], scores: dict) -> int:
    weight = sum(i["weight"] for i in items) or 1
    got = sum(i["weight"] * scores.get(i["key"], 0) / 2 for i in items)
    return round(100 * got / weight)


def by_rules(items, lines) -> dict:
    agent = [ln["text"] for ln in lines if ln["who"] == "agent"]
    out = {}
    for item in items:
        words = PHRASES.get(
            item["key"], [w for w in text.words_of(f"{item['label']} {item.get('hint', '')}")][:6]
        )
        found = [(i, ln, w) for i, ln in enumerate(agent) for w in text.hits(ln, words)[:1]]
        score, reason = 0, f"No line of the agent shows {item['label'].lower()}."
        if found:
            score, reason = 1, f"Found “{found[0][2]}”."
            if item["key"] == "greeting" and found[0][0] == 0:
                score, reason = 2, "Greets in the first line."
            elif item["key"] == "closing" and found[-1][0] == len(agent) - 1:
                score, reason = 2, "Closes in the last line."
            elif item["key"] == "empathy" and len({w for _, _, w in found}) >= 2:
                score, reason = 2, "Acknowledges it more than once."
            elif item["key"] in ("identity", "resolution"):
                score = 2
                customer_end = [ln["text"] for ln in lines if ln["who"] == "customer"][-1:]
                if item["key"] == "resolution" and not text.hits(" ".join(customer_end), text.POSITIVE):
                    score, reason = 1, f"Found “{found[0][2]}”, but the customer did not confirm it worked."
            elif item["key"] not in PHRASES:
                score = 2
        evidence = list(dict.fromkeys(text.excerpt(ln, w, 140) for _, ln, w in found))[:2]
        out[item["key"]] = {"score": score, "evidence": evidence, "reason": reason}
    return out


def by_model(org, items, lines, user=None) -> dict | None:
    answer = llm.ask(
        org,
        "qa",
        task="qa",
        instructions="Score the agent on each item: 0 missed, 1 partly, 2 done. Answer JSON: "
        '{"items": {"<key>": {"score": 0-2, "evidence": [exact quotes of the agent], "reason": str}}}. '
        "Quote only lines that start with 'agent:'.",
        data=[
            ("scorecard", "\n".join(f"{i['key']}: {i['label']}. {i.get('hint', '')}" for i in items)),
            ("transcript", "\n".join(f"{ln['who']}: {ln['text']}" for ln in lines)),
        ],
        user=user,
    )
    if not answer or not isinstance(answer.get("items"), dict):
        return None
    agent = "\n".join(ln["text"] for ln in lines if ln["who"] == "agent").lower()
    rules = by_rules(items, lines)
    out, fixed = {}, 0
    for item in items:
        got = answer["items"].get(item["key"])
        if not isinstance(got, dict) or got.get("score") not in SCORES:
            out[item["key"]], fixed = rules[item["key"]], fixed + 1
            continue
        evidence = [
            q
            for q in (got.get("evidence") or [])
            if isinstance(q, str) and q.strip() and q.lower().strip(" .\"'“”") in agent
        ]
        if got["score"] > 0 and not evidence:
            out[item["key"]], fixed = rules[item["key"]], fixed + 1  # a point needs the agent's own words
            continue
        out[item["key"]] = {
            "score": got["score"],
            "evidence": evidence[:2],
            "reason": str(got.get("reason", ""))[:200],
        }
    if fixed:
        llm.rejected(org, user, "qa", "qa")
    return out


def agent_of(target):
    from calls.models import Call
    from inbox.models import MessageKind

    if isinstance(target, Call):
        return target.agent
    last = (
        target.messages.filter(kind=MessageKind.OUTGOING).exclude(author=None).order_by("-created_at").first()
    )
    return last.author if last else target.assignee


@transaction.atomic
def prescore(user, target, request=None, *, again: bool = False) -> QAReview:
    from calls.models import Call

    org = target.org
    field = "call" if isinstance(target, Call) else "conversation"
    row = QAReview.objects.for_org(org).select_for_update(of=("self",)).filter(**{field: target}).first()
    if row and (row.status == ReviewStatus.FINAL or not again):
        return row
    agent = agent_of(target)
    if agent is None:
        raise ValidationError({"detail": "Nobody from the team took part, so there is nobody to score."})
    items, lines = scorecard(org), lines_of(target)
    if not any(ln["who"] == "agent" for ln in lines):
        raise ValidationError({"detail": "There is nothing the agent said to score."})
    found = by_model(org, items, lines, user)
    source = Source.AI if found else Source.RULES
    found = found or by_rules(items, lines)
    scores = {k: v["score"] for k, v in found.items()}
    values = {
        "agent": agent,
        "items": items,
        "ai_scores": found,
        "scores": scores,
        "ai_total": total(items, scores),
        "total": total(items, scores),
        "source": source,
    }
    if row:
        for k, v in values.items():
            setattr(row, k, v)
        row.save()
    else:
        row = QAReview.objects.for_org(org).create(**{field: target}, **values)
    audit(request, "qa.prescored", actor=user, target=row, source=source)
    return row


@transaction.atomic
def review(user, row: QAReview, values: dict, request=None) -> QAReview:
    """Only a draft can change. `finalise` makes it final, and the agent can then see it."""
    row = QAReview.objects.for_org(row.org).select_for_update(of=("self",)).get(pk=row.pk)
    if row.status == ReviewStatus.FINAL:
        raise ValidationError({"detail": "This review is final."})
    if "scores" in values:
        scores = values["scores"]
        keys = {i["key"] for i in row.items}
        if (
            not isinstance(scores, dict)
            or set(scores) - keys
            or any(v not in SCORES for v in scores.values())
        ):
            raise ValidationError({"scores": "Give 0, 1 or 2 for items of this scorecard."})
        row.scores = {**row.scores, **scores}
        row.total = total(row.items, row.scores)
    if "feedback" in values:
        row.feedback = str(values["feedback"])[:4000]
    if values.get("finalise"):
        row.status, row.finalised_by, row.finalised_at = ReviewStatus.FINAL, user, timezone.now()
        from . import feedback

        changed = sum(1 for k, v in row.scores.items() if row.ai_scores.get(k, {}).get("score") != v)
        feedback.record(user, "qa", "prescore", str(row.pk), row.source, accepted=changed == 0)
        from notifications.services import notify

        notify(
            row.agent,
            org=row.org,
            kind="qa_final",
            title="A quality review of your work is ready",
            body=f"Score: {row.total} out of 100.",
            link=f"/qa/{row.pk}",
        )
    row.save()
    audit(
        request,
        "qa.finalised" if values.get("finalise") else "qa.reviewed",
        actor=user,
        target=row,
        total=row.total,
    )
    return row


def visible_reviews(user):
    rows = QAReview.objects.for_org(user.org).select_related("agent", "call", "conversation", "finalised_by")
    if in_scope(user, "qa.all"):
        return rows
    return rows.filter(agent=user, status=ReviewStatus.FINAL)


def candidates(org, limit: int = 30) -> list[dict]:
    """Recent answered calls and chats with no review yet."""
    from calls.models import Call
    from inbox.models import Conversation, MessageKind

    since = timezone.now() - timedelta(days=30)
    reviewed_calls = QAReview.objects.for_org(org).exclude(call=None).values("call")
    reviewed_chats = QAReview.objects.for_org(org).exclude(conversation=None).values("conversation")
    calls = (
        Call.objects.for_org(org)
        .filter(status="ended", created_at__gte=since)
        .exclude(answered_at=None)
        .exclude(agent=None)
        .exclude(transcript=[])
        .exclude(pk__in=reviewed_calls)
        .select_related("agent", "contact")
        .order_by("-created_at")[:limit]
    )
    chats = (
        Conversation.objects.for_org(org)
        .filter(created_at__gte=since, merged_into=None)
        .filter(Q(channel="chat") | Q(channel="email"))
        .filter(messages__kind=MessageKind.OUTGOING)
        .exclude(pk__in=reviewed_chats)
        .distinct()
        .select_related("assignee", "contact", "ticket")
        .order_by("-last_message_at")[:limit]
    )
    out = [
        {
            "kind": "call",
            "id": str(c.pk),
            "title": f"Call with {c.caller_name or (c.contact.name if c.contact else c.number)}",
            "agent": c.agent.full_name,
            "at": c.created_at.isoformat(),
        }
        for c in calls
    ]
    out += [
        {
            "kind": "conversation",
            "id": str(c.pk),
            "title": _conversation_title(c),
            "agent": c.assignee.full_name if c.assignee else "",
            "at": c.last_message_at.isoformat(),
        }
        for c in chats
    ]
    return sorted(out, key=lambda r: r["at"], reverse=True)[:limit]


def dashboard(org, weeks: int = 8) -> dict:
    rows = list(QAReview.objects.for_org(org).filter(status=ReviewStatus.FINAL).select_related("agent"))
    agents: dict = {}
    for r in rows:
        agents.setdefault(str(r.agent_id), {"id": str(r.agent_id), "name": r.agent.full_name, "totals": []})[
            "totals"
        ].append(r.total)
    per_agent = sorted(
        (
            {
                "id": a["id"],
                "name": a["name"],
                "reviews": len(a["totals"]),
                "average": round(sum(a["totals"]) / len(a["totals"])),
            }
            for a in agents.values()
        ),
        key=lambda a: a["name"],
    )
    per_item: dict = {}
    for r in rows:
        for item in r.items:
            entry = per_item.setdefault(
                item["key"], {"key": item["key"], "label": item["label"], "got": 0, "of": 0}
            )
            entry["got"] += r.scores.get(item["key"], 0)
            entry["of"] += 2
    items = [
        {"key": e["key"], "label": e["label"], "percent": round(100 * e["got"] / e["of"])}
        for e in per_item.values()
        if e["of"]
    ]
    now = timezone.now()
    start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    trend = []
    for w in range(weeks - 1, -1, -1):
        begin = start - timedelta(weeks=w)
        week = [
            r.total for r in rows if begin <= (r.finalised_at or r.created_at) < begin + timedelta(weeks=1)
        ]
        trend.append(
            {
                "week": begin.date().isoformat(),
                "average": round(sum(week) / len(week)) if week else None,
                "reviews": len(week),
            }
        )
    drafts = QAReview.objects.for_org(org).filter(status=ReviewStatus.DRAFT).count()
    return {
        "agents": per_agent,
        "items": sorted(items, key=lambda i: i["label"]),
        "coach": sorted(items, key=lambda i: i["percent"])[:3],
        "trend": trend,
        "drafts": drafts,
        "final": len(rows),
    }


def _ticket_of(conversation) -> dict | None:
    ticket = getattr(conversation, "ticket", None)
    return {"id": str(ticket.pk), "number": ticket.code} if ticket else None


def _conversation_title(conversation) -> str:
    """A ticket's chat or email is reviewed as that ticket: "CD-000123 · Broken lamp"."""
    ticket = _ticket_of(conversation)
    return f"{ticket['number']} · {conversation.subject}" if ticket else conversation.subject


def _caller(call) -> str:
    return call.caller_name or (call.contact.name if call.contact_id else "") or "a caller"


def review_dict(r: QAReview, viewer=None) -> dict:
    target = r.call or r.conversation
    is_call = r.call_id is not None
    return {
        "id": str(r.pk),
        "kind": "call" if is_call else "conversation",
        "target": str(target.pk) if target else None,
        "title": (f"Call with {_caller(r.call)}" if is_call else _conversation_title(r.conversation))
        if target
        else "",
        "ticket": _ticket_of(r.conversation) if not is_call and target else None,
        "agent": {"id": str(r.agent_id), "name": r.agent.full_name},
        "items": r.items,
        "ai_scores": r.ai_scores,
        "scores": r.scores,
        "ai_total": r.ai_total,
        "total": r.total,
        "feedback": r.feedback,
        "status": r.status,
        "source": r.source,
        "created_at": r.created_at.isoformat(),
        "finalised_at": r.finalised_at.isoformat() if r.finalised_at else None,
        "finalised_by": r.finalised_by.full_name if r.finalised_by else None,
        "lines": lines_of(target) if target else [],
    }
