# ruff: noqa: E501  (word lists and sample lines read best one per line)
"""Sales coaching: lead scores, objections and follow-up drafts.

The lead score is arithmetic, never a model: each reason is one input and the points it gave, so a rep can
see exactly why. Objections are found in what the person called said (never in the rep's lines) and are
answered from the playbook a supervisor edits; the model may only point at playbook entries."""

import re

from django.db import transaction
from rest_framework.exceptions import ValidationError

from core.audit import audit

from . import llm, text
from .config import feature_on
from .models import CallCoaching, Objection

PLAYBOOK = [
    (
        "price",
        "Price",
        "expensive, too costly, costs too much, too much money, cheaper, budget, can't afford, cannot afford, price is high, out of my range",
        "Ask what they compare it with, then show what the price includes. Offer the smaller option before any discount; never promise one you cannot confirm.",
    ),
    (
        "timing",
        "Timing",
        "not now, bad time, call me later, call back later, next month, next week, after the festival, busy right now, not the right time, in a few months",
        "Agree on a date and time for the next call, and send the details today so they can read them first.",
    ),
    (
        "competitor",
        "Another provider",
        "already have, another provider, other company, competitor, switching from, current provider, under contract, locked in",
        "Ask what they like about their current choice and when the contract ends. Plan the next call for before then.",
    ),
    (
        "decision",
        "Not the decision maker",
        "ask my, my partner, my husband, my wife, my boss, my manager, the owner, not my decision, need to discuss, talk to my",
        "Ask who decides and offer to send a short summary they can share, or a call with both of them.",
    ),
]
PRICE_WORDS = ["price", "pricing", "cost", "quote", "rate", "how much", "charges"]
STAGE_POINTS = {"new": 20, "contacted": 35, "interested": 60, "follow_up": 55, "converted": 100, "lost": 5}


def playbook(org) -> list[Objection]:
    from .config import memo

    rows = memo(("playbook", org.pk), lambda: list(Objection.objects.for_org(org)))
    if rows:
        return rows
    return [
        Objection(
            org=org,
            key=k,
            label=label,
            keywords=[w.strip() for w in words.split(",")],
            response=r,
            position=i,
        )
        for i, (k, label, words, r) in enumerate(PLAYBOOK)
    ]


def save_playbook(user, items, request=None) -> list[Objection]:
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        raise ValidationError({"items": "Give 1 to 20 objections."})
    clean, keys = [], set()
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValidationError({"items": "Each objection needs a key, a label, keywords and a response."})
        key = re.sub(r"[^a-z0-9_]", "", str(item.get("key", "")).lower())[:30]
        label = str(item.get("label", "")).strip()[:60]
        words = item.get("keywords")
        response = str(item.get("response", "")).strip()[:1000]
        if not key or key in keys or not label or not response:
            raise ValidationError({"items": "Each objection needs its own key, a label and a response."})
        if not isinstance(words, list) or not words or any(not isinstance(w, str) for w in words):
            raise ValidationError({"items": f"{label}: give at least one keyword."})
        keys.add(key)
        clean.append(
            Objection(
                org=user.org,
                key=key,
                label=label,
                keywords=[w.strip().lower()[:40] for w in words if w.strip()][:30],
                response=response,
                position=i,
            )
        )
    with transaction.atomic():
        Objection.objects.for_org(user.org).delete()
        Objection.objects.for_org(user.org).bulk_create(clean)
    audit(request, "coaching.playbook_changed", actor=user, org=user.org, keys=sorted(keys))
    return clean


def caller_lines(attempt) -> list[str]:
    return [ln["text"] for ln in (attempt.call.transcript or []) if ln.get("who") == "caller"]


def detect(org, lines: list[str]) -> list[dict]:
    out = []
    for o in playbook(org):
        for line in lines:
            found = text.hits(line, o.keywords)
            if found:
                out.append(
                    {
                        "key": o.key,
                        "label": o.label,
                        "quote": text.excerpt(line, found[0], 160),
                        "response": o.response,
                    }
                )
                break
    return out


def detect_with_model(org, lines, user=None) -> tuple[list[dict], str]:
    rules = detect(org, lines)
    book = {o.key: o for o in playbook(org)}
    answer = llm.ask(
        org,
        "coaching",
        task="objections",
        instructions='Find the objections the person called raised. Answer JSON: {"objections": [{"key": one of '
        f'{list(book)}, "quote": the exact words they said}}]}}.',
        data=[
            ("playbook", "\n".join(f"{o.key}: {o.label} | {', '.join(o.keywords)}" for o in book.values())),
            ("what the person said", "\n".join(lines)),
        ],
        user=user,
    )
    if not answer or not isinstance(answer.get("objections"), list):
        return rules, "rules"
    said = "\n".join(lines).lower()
    out = []
    for o in answer["objections"][:6]:
        if not isinstance(o, dict) or o.get("key") not in book or not isinstance(o.get("quote"), str):
            continue
        quote = o["quote"].strip(" .\"'“”")
        if len(quote) < 3 or quote.lower() not in said:
            continue  # only words the person really said
        entry = book[o["key"]]
        if entry.key not in [x["key"] for x in out]:
            out.append(
                {"key": entry.key, "label": entry.label, "quote": quote[:160], "response": entry.response}
            )
    if len(out) != len(answer["objections"][:6]):
        llm.rejected(org, user, "coaching", "objections")
    return out, "ai"


def follow_up_draft(attempt, objections: list[dict]) -> str:
    lead = attempt.lead
    first = (lead.name or "").split()[0] if lead.name else "there"
    rep = (attempt.rep.full_name or "").split()[0] if attempt.rep else "the team"
    lines = [
        f"Hi {first},",
        "",
        f"Thank you for your time on the phone today. This is {rep} from {attempt.org.name}.",
    ]
    keys = [o["key"] for o in objections]
    if "price" in keys:
        lines.append(
            "You asked about the price: the options and what each includes are [confirm the plan details and prices]."
        )
    if "timing" in keys:
        lines.append("As agreed, I will call you again on [confirm the date and time].")
    if "decision" in keys:
        lines.append(
            "Here is a short summary you can share with whoever decides with you: [confirm the summary]."
        )
    if "competitor" in keys:
        lines.append("When your current contract ends, I would be glad to compare the two side by side.")
    if not keys:
        lines.append("As promised, here are the details we talked about: [confirm the details].")
    lines += ["", "Kind regards,", rep]
    return "\n".join(lines)


def analyse(attempt, user=None) -> CallCoaching | None:
    """After the outcome of a sales call is saved. Calls nobody answered have nothing to find."""
    if not feature_on(attempt.org, "coaching") or attempt.call.answered_at is None:
        return None
    lines = caller_lines(attempt) + ([attempt.notes] if attempt.notes else [])
    objections, source = (
        detect_with_model(attempt.org, lines, user)
        if llm.model_available(attempt.org)
        else (detect(attempt.org, lines), "rules")
    )
    draft = follow_up_draft(attempt, objections)
    row, _ = CallCoaching.objects.for_org(attempt.org).update_or_create(
        attempt=attempt, defaults={"objections": objections, "follow_up": draft, "source": source}
    )
    return row


def lead_score(lead) -> tuple[int, list[dict]]:
    """0 to 100, and the reasons, each with its points. Only facts about this lead go in."""
    from sales.models import Attempt, FollowUp

    reasons = []

    def add(points: int, why: str):
        if points:
            reasons.append({"text": why, "points": points})

    stage_points = STAGE_POINTS.get(lead.stage, 20)
    reasons.append({"text": f"Stage: {lead.get_stage_display().lower()}", "points": stage_points})
    attempts = list(
        Attempt.objects.for_org(lead.org)
        .filter(lead=lead)
        .select_related("call", "coaching")
        .order_by("created_at")
    )
    talked = [a for a in attempts if a.call.answered_at is not None]
    missed = [a for a in attempts if a.call.answered_at is None]
    said = " ".join(
        ln["text"] for a in talked for ln in (a.call.transcript or []) if ln.get("who") == "caller"
    )
    said += " " + " ".join(a.notes for a in attempts)
    asks = sum(len(re.findall(rf"(?<![a-z]){re.escape(w)}(?![a-z])", said.lower())) for w in PRICE_WORDS)
    if asks:
        times = {1: "once", 2: "twice"}.get(asks, f"{asks} times")
        add(min(asks, 2) * 8, f"Asked about pricing {times}")
    if FollowUp.objects.for_org(lead.org).filter(lead=lead, status="open").exists():
        add(10, "Callback requested")
    if len(talked) >= 2:
        add(5, f"Spoke {len(talked)} times")
    if len(missed) >= 3 and not talked:
        add(-10, f"Not reached in {len(missed)} tries")
    if "warm" in lead.tags:
        add(10, "Tagged warm")
    if lead.source.lower().startswith("referr"):
        add(8, "Came by referral")
    if lead.company:
        add(5, "Company given")
    found = (
        {o["key"] for a in talked if hasattr(a, "coaching") for o in a.coaching.objections}
        if talked
        else set()
    )
    for key, points, why in (
        ("timing", -5, "Said it is not the right time"),
        ("decision", -5, "Is not the one who decides"),
        ("competitor", -5, "Uses another provider"),
    ):
        if key in found:
            add(points, why)
    if not lead.consent_source:
        reasons.append({"text": "No consent recorded: the dialer skips this lead", "points": 0})
    score = max(0, min(100, sum(r["points"] for r in reasons)))
    if lead.stage in ("converted", "lost"):
        score = STAGE_POINTS[lead.stage]
        reasons = [reasons[0]]
    return score, reasons


def rescore(lead) -> None:
    if not feature_on(lead.org, "coaching"):
        return
    score, reasons = lead_score(lead)
    if (score, reasons) != (lead.score, lead.score_reasons):
        type(lead).objects.for_org(lead.org).filter(pk=lead.pk).update(score=score, score_reasons=reasons)
        lead.score, lead.score_reasons = score, reasons


def after_outcome(attempt, user=None) -> None:
    """Called by sales.services.record_outcome. Coaching must never stop an outcome from being saved."""
    try:
        with transaction.atomic():
            analyse(attempt, user)
            rescore(attempt.lead)
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception("Coaching failed for attempt %s", attempt.pk)


def coaching_dict(row: CallCoaching | None) -> dict | None:
    if row is None:
        return None
    return {
        "objections": row.objections,
        "follow_up": row.follow_up,
        "source": row.source,
        "label": "From the sample transcript and the notes. Check before you send anything.",
    }
