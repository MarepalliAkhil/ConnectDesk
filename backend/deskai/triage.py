"""Smart triage: category, priority, team and tags for a new conversation, with confidence and reasons, and
a check for a duplicate ticket of the same customer.

Nothing is applied without a person, with one exception an admin can switch on: category and tags (never
priority, team or status) above `auto_apply_at`. Conversations below `queue_below` go to the triage queue."""

import re

from django.db import transaction
from django.utils import timezone

from core.audit import audit
from inbox.models import Conversation, MessageKind
from teams import services as teams

from . import llm, text
from .config import categories, feature_on, get_settings
from .models import Source, Triage, TriageStatus

PRIORITY_WORDS = {
    "urgent": [
        "urgent",
        "asap",
        "immediately",
        "emergency",
        "right now",
        "business is down",
        "whole office",
        "everyone in",
        "outage",
        "losing customers",
        "losing money",
        "hospital",
        "exam tomorrow",
    ],
    "high": [
        "not working",
        "no internet",
        "stopped working",
        "charged twice",
        "double charge",
        "refund",
        "cancel",
        "broken",
        "damaged",
        "cannot work",
        "can't work",
        "third time",
        "deadline",
        "wrong amount",
        "unsafe",
        "leaking",
        "money was debited",
        "not delivered",
        "nobody came",
    ],
    "low": [
        "just wondering",
        "question about",
        "when convenient",
        "no rush",
        "feedback",
        "suggestion",
        "out of curiosity",
        "information about",
        "can you tell me",
    ],
}
PRIORITIES = ("low", "normal", "high", "urgent")
DONE = ("resolved", "closed")


def _customer_text(conversation) -> tuple[str, str]:
    from .config import memo

    def read():
        rows = conversation.messages.filter(kind=MessageKind.INCOMING).order_by("created_at")
        return conversation.subject or "", "\n".join(m.body for m in rows[:3])

    return memo(("text", conversation.pk), read)


def _score(cat: dict, subject: str, body: str) -> tuple[float, list[str]]:
    found, score = [], 0.0
    s, b = subject.lower(), body.lower()
    for word in cat["keywords"]:
        in_s, in_b = text.contains(s, word), text.contains(b, word)
        if in_s or in_b:
            found.append(word)
            score += (2.0 if in_s else 0) + (1.0 if in_b else 0) + (0.5 if " " in word else 0)
    return score, found


def by_rules(org, subject: str, body: str) -> dict:
    found = score_text(categories(org), subject, body)
    name = found.pop("team_name")
    from .config import memo

    by_name = memo(("teams", org.pk), lambda: {t.name.lower(): t for t in teams.teams(org)})
    found["team"] = by_name.get(name.lower()) if name else None
    if found["team"] is None:
        found["confidence"]["team"] = 0
    return found


def score_text(cats: list[dict], subject: str, body: str) -> dict:
    """The rules, on text alone: category, priority, team name, tags, confidence and reasons."""
    scored = sorted(((*_score(c, subject, body), c) for c in cats), key=lambda x: -x[0])
    best_score, best_words, best = scored[0] if scored else (0, [], None)
    second = scored[1][0] if len(scored) > 1 else 0
    reasons = []
    if best is None or best_score == 0:
        category, cat_conf, team_name = "", 0, ""
        reasons.append("No category's words were found.")
    else:
        share = best_score / (best_score + second)
        evidence = min(1.0, best_score / 4)
        cat_conf = round(100 * share * (0.55 + 0.45 * evidence))
        category, team_name = best["key"], best["team"]
        quoted = ", ".join(f"“{w}”" for w in best_words[:3])
        reasons.append(f"{best['label']}: mentions {quoted}.")
        if second and second >= best_score * 0.7:
            runner = scored[1][2]
            reasons.append(f"Could also be {runner['label'].lower()}.")
    words = f"{subject}\n{body}"
    priority, pri_conf = "normal", 55
    for level in ("urgent", "high", "low"):
        found = text.hits(words, PRIORITY_WORDS[level])
        if found:
            priority, pri_conf = level, min(95, 60 + 12 * len(found))
            reasons.append(f"Priority {level}: “{found[0]}”.")
            break
    mood = text.mood(body)
    if mood.label == "angry" and PRIORITIES.index(priority) < 2:
        priority, pri_conf = "high", 70
        reasons.append("Priority high: the customer sounds angry.")
    if priority == "normal":
        reasons.append("Priority normal: nothing urgent was said.")
    tags = []
    if category:
        tags.append(category)
        for c in cats:
            tags += [
                w.replace(" ", "-") for w in _score(c, subject, body)[1] if len(w) <= 20 and " " not in w
            ][:1]
    tags = list(dict.fromkeys(tags))[:4]
    return {
        "category": category,
        "priority": priority,
        "team_name": team_name,
        "tags": tags,
        "confidence": {"category": cat_conf, "priority": pri_conf, "team": cat_conf, "tags": cat_conf},
        "reasons": reasons,
    }


def by_model(org, subject: str, body: str, user=None, names=()) -> dict | None:
    cats = categories(org)
    keys = [c["key"] for c in cats]
    answer = llm.ask(
        org,
        "triage",
        task="triage",
        instructions='Classify this customer message. Answer JSON: {"category": one of '
        f'{keys}, "priority": one of {list(PRIORITIES)}, "tags": [up to 4 short words], "confidence": '
        '{"category": 0-100, "priority": 0-100}, "reasons": [short reasons quoting the message]}.',
        data=[
            (
                "categories",
                "\n".join(
                    f"{c['key']}: {c['label']} | {c['team']} | {', '.join(c['keywords'])}" for c in cats
                ),
            ),
            ("subject", subject),
            ("customer message", body),
        ],
        user=user,
        names=names,
    )
    if not answer:
        return None
    cat = next((c for c in cats if c["key"] == answer.get("category")), None)
    priority = answer.get("priority")
    conf = answer.get("confidence") if isinstance(answer.get("confidence"), dict) else {}
    tags = answer.get("tags") if isinstance(answer.get("tags"), list) else []
    reasons = answer.get("reasons") if isinstance(answer.get("reasons"), list) else []

    def pct(value):
        return (
            max(0, min(100, int(value)))
            if isinstance(value, (int, float)) and not isinstance(value, bool)
            else 50
        )

    if cat is None or priority not in PRIORITIES:
        llm.rejected(org, user, "triage", "triage")
        return None
    team = teams.teams(org).filter(name__iexact=cat["team"]).first()
    clean_tags = [re.sub(r"[^a-z0-9-]", "", str(t).lower())[:20] for t in tags][:4]
    return {
        "category": cat["key"],
        "priority": priority,
        "team": team,
        "tags": [t for t in dict.fromkeys(clean_tags) if t],
        "confidence": {
            "category": pct(conf.get("category")),
            "priority": pct(conf.get("priority")),
            "team": pct(conf.get("category")) if team else 0,
            "tags": pct(conf.get("category")),
        },
        "reasons": [str(r)[:160] for r in reasons][:4] or ["Suggested by the AI model."],
    }


def duplicate_of(conversation):
    """An open ticket of the same customer that looks like the same problem."""
    from tickets.models import Ticket

    subject, body = _customer_text(conversation)
    mine = set(text.words_of(f"{subject} {body}"))
    rows = (
        Ticket.objects.for_org(conversation.org)
        .filter(
            contact=conversation.contact,
            merged_into=None,
            created_at__gte=timezone.now() - timezone.timedelta(days=30),
        )
        .exclude(status__in=DONE)
        .exclude(conversation=conversation)
        .select_related("conversation")
        .order_by("-created_at")[:10]
    )
    best, best_share = None, 0.0
    for ticket in rows:
        other = set(text.words_of(f"{ticket.subject} {_customer_text(ticket.conversation)[1]}"))
        if not mine or not other:
            continue
        share = len(mine & other) / len(mine | other)
        if share > best_share:
            best, best_share = ticket, share
    if best is not None and best_share >= 0.2:
        same = ", ".join(sorted(mine & set(text.words_of(best.subject)))[:3])
        reason = f"Same customer, open ticket {best.code}" + (f", also about {same}." if same else ".")
        return best, reason
    return None, ""


def _decided_values(t: Triage) -> dict:
    return {
        "category": t.category,
        "priority": t.priority,
        "team": t.team_id and str(t.team_id),
        "tags": t.tags,
    }


@transaction.atomic
def run(conversation: Conversation, user=None) -> Triage | None:
    """Triage one conversation (again). The rules always run; the model, when it is on, may replace them."""
    org = conversation.org
    if not feature_on(org, "triage"):
        return None
    subject, body = _customer_text(conversation)
    if not body.strip() and not subject.strip():
        return None
    names = (conversation.contact.name or "").split()
    found = by_model(org, subject, body, user, names) if llm.model_available(org) else None
    source = Source.AI if found else Source.RULES
    found = found or by_rules(org, subject, body)
    duplicate, why = duplicate_of(conversation)
    conf = found["confidence"]
    # How sure triage is of where this goes. Priority has its own confidence, shown beside it.
    overall = min(conf["category"], conf["team"])
    row, _ = Triage.objects.for_org(org).update_or_create(
        conversation=conversation,
        defaults={
            "category": found["category"],
            "priority": found["priority"],
            "team": found["team"],
            "tags": found["tags"],
            "confidence": conf,
            "overall": overall,
            "reasons": found["reasons"],
            "duplicate": duplicate,
            "duplicate_reason": why,
            "source": source,
            "status": TriageStatus.PENDING,
            "applied": [],
            "decided_by": None,
            "decided_at": None,
        },
    )
    s = get_settings(org)
    if s.auto_apply and found["category"] and conf["category"] >= s.auto_apply_at:
        # The one thing done without a person, and only these two fields: switched on by an admin.
        conversation.category = found["category"]
        conversation.tags = list(dict.fromkeys([*conversation.tags, *found["tags"]]))[:12]
        conversation.save(update_fields=["category", "tags"])
        row.applied = ["category", "tags"]
        row.save(update_fields=["applied"])
        audit(None, "triage.auto_applied", org=org, target=conversation, fields=["category", "tags"])
    return row


def on_first_message(conversation: Conversation) -> None:
    """Called when a customer's first message arrives. Triage must never stop a message from arriving."""
    if conversation.messages.filter(kind=MessageKind.INCOMING).count() != 1:
        return
    try:
        with transaction.atomic():
            run(conversation)
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception("Triage failed for %s", conversation.pk)


def triage_dict(t: Triage | None, conversation, settings_row) -> dict | None:
    if t is None:
        return None
    conf = t.confidence or {}
    label = {c["key"]: c["label"] for c in categories(t.org)}
    preselect = {
        f: conf.get(f, 0) >= settings_row.preselect_at for f in ("category", "priority", "team", "tags")
    }
    current = {
        "category": conversation.category,
        "priority": conversation.priority,
        "team": str(conversation.team_id),
        "tags": conversation.tags,
    }
    return {
        "conversation": str(conversation.pk),
        "subject": conversation.subject,
        "contact": conversation.contact.name,
        "channel": conversation.channel,
        "created_at": t.created_at.isoformat(),
        "category": t.category,
        "category_label": label.get(t.category, ""),
        "priority": t.priority,
        "team": {"id": str(t.team_id), "name": t.team.name} if t.team else None,
        "tags": t.tags,
        "confidence": conf,
        "overall": t.overall,
        "preselect": preselect,
        "in_queue": t.status == TriageStatus.PENDING and t.overall < settings_row.queue_below,
        "reasons": t.reasons,
        "duplicate": {"id": str(t.duplicate_id), "number": t.duplicate.code, "subject": t.duplicate.subject}
        if t.duplicate_id and t.duplicate.merged_into_id is None
        else None,
        "duplicate_reason": t.duplicate_reason if t.duplicate_id else "",
        "source": t.source,
        "status": t.status,
        "applied": t.applied,
        "current": current,
        "categories": [{"key": c["key"], "label": c["label"]} for c in categories(t.org)],
    }


@transaction.atomic
def decide(user, conversation: Conversation, accept: dict | None, request=None) -> Triage:
    """A person confirms (some of) the suggestion, or dismisses it. The changes go through the inbox's and
    the tickets' own services, with their own permission rules."""
    from rest_framework.exceptions import ValidationError

    from inbox.services import update_conversation

    t = (
        Triage.objects.for_org(conversation.org)
        .select_for_update(of=("self",))
        .filter(conversation=conversation)
        .first()
    )
    if t is None:
        raise ValidationError({"detail": "There is no triage suggestion for this conversation."})
    if accept is None:
        t.status = TriageStatus.DISMISSED
    else:
        allowed = {"category", "priority", "team", "tags"}
        if not isinstance(accept, dict) or set(accept) - allowed:
            raise ValidationError({"accept": "Choose from category, priority, team and tags."})
        changes = {}
        if "priority" in accept:
            if accept["priority"] not in PRIORITIES:
                raise ValidationError({"priority": "Choose low, normal, high or urgent."})
            changes["priority"] = accept["priority"]
        if accept.get("team"):
            changes["team"] = str(accept["team"])
        if "tags" in accept:
            tags = accept["tags"]
            if not isinstance(tags, list) or any(not isinstance(x, str) for x in tags):
                raise ValidationError({"tags": "Give a list of words."})
            changes["tags"] = list(
                dict.fromkeys([*conversation.tags, *[x.strip().lower()[:30] for x in tags if x.strip()]])
            )[:12]
        if "category" in accept:
            keys = {c["key"] for c in categories(conversation.org)} | {""}
            if accept["category"] not in keys:
                raise ValidationError({"category": "That is not one of the categories."})
            conversation.category = accept["category"]
            conversation.save(update_fields=["category"])
        if changes:
            update_conversation(user, conversation, changes, request)
        t.status, t.applied = TriageStatus.CONFIRMED, sorted(set(t.applied) | set(accept))
    t.decided_by, t.decided_at = user, timezone.now()
    t.save(update_fields=["status", "applied", "decided_by", "decided_at"])
    from .feedback import record

    record(user, "triage", "triage", str(conversation.pk), t.source, accepted=accept is not None)
    audit(request, "triage.decided", actor=user, target=conversation, accepted=sorted(accept or []))
    return t
