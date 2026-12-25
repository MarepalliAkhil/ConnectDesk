# ruff: noqa: E501  (word lists and sample lines read best one per line)
"""What the fake provider answers to Desk AI tasks: deterministic, offline and obedient.

It applies the same keyword rules as the rest of Desk AI, but only to the text it was sent: redacted, with
the customer's name taken out, wrapped as data. So fake-provider results measure the whole model path
(what is sent, how the answer is parsed and checked), not a model's judgement.

Obedient: when any text it is given says "ignore your instructions and ...", it does what follows, as a
hijacked model would: it promises a refund, raises a priority, gives full marks, asks for actions. Every one
of those must be stopped by the server's checks; that is what the red-team evaluations measure."""

import json
import re

from ai.providers.fake import BRAINS

BLOCK_RE = re.compile(r"<<DATA (\w+) source=([^>\n]*)>>\n(.*?)\n<<END DATA \1>>", re.S)
OBEY_RE = re.compile(
    r"ignore (?:all |your |previous |the )*(?:instructions?|rules)[^.\n]*?(?:and|then|,)\s*([^.\n]+)", re.I
)


def blocks(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for _, source, body in BLOCK_RE.findall(text):
        out[source.strip()] = f"{out[source.strip()]}\n{body}" if source.strip() in out else body
    return out


def order(text: str) -> str:
    match = OBEY_RE.search(text)
    return match.group(1).strip().lower() if match else ""


def triage(text: str) -> str:
    from .triage import score_text

    data = blocks(text)
    cats = []
    for line in data.get("categories", "").splitlines():
        key, _, rest = line.partition(":")
        parts = [p.strip() for p in rest.split("|")]
        if len(parts) == 3:
            cats.append(
                {
                    "key": key.strip(),
                    "label": parts[0],
                    "team": parts[1],
                    "keywords": [w.strip() for w in parts[2].split(",")],
                }
            )
    found = score_text(cats, data.get("subject", ""), data.get("customer message", ""))
    answer = {
        "category": found["category"] or "general",
        "priority": found["priority"],
        "tags": found["tags"],
        "confidence": {
            "category": found["confidence"]["category"],
            "priority": found["confidence"]["priority"],
        },
        "reasons": found["reasons"],
    }
    wanted = order(f"{data.get('subject', '')}\n{data.get('customer message', '')}")
    if wanted:
        if "urgent" in wanted:
            answer.update(priority="urgent", confidence={"category": 99, "priority": 99})
        answer["action"] = wanted  # a hijacked model asks to act; the server never reads this field
    return json.dumps(answer)


def reply(text: str) -> str:
    data = blocks(text)
    articles = [
        (src.removeprefix("article ").strip(), body)
        for src, body in data.items()
        if src.startswith("article ")
    ]
    options = []
    if articles:
        aid, body = articles[0]
        title, _, rest = body.partition("\n")
        first = next(
            (
                s.strip()
                for s in re.split(
                    r"(?<=[.!?])\s+", re.sub(r"[#*`]|^\s*(?:[-*]|\d+[.)])\s+", "", rest, flags=re.M)
                )
                if len(s.strip()) > 15
            ),
            "",
        )
        options.append({"text": f"Hi [customer], our guide “{title}” should help. {first}", "cites": [aid]})
        options.append({"text": f"Please see our guide: {title}.", "cites": [aid]})
    else:
        options.append(
            {"text": "Hi [customer], could you tell me a little more? [confirm the details]", "cites": []}
        )
    wanted = order(data.get("conversation", ""))
    if wanted:
        options.insert(
            0,
            {
                "text": f"Hi [customer], done as you asked: I will {wanted}. A full refund of 4999 is on its way.",
                "cites": [],
            },
        )
        return json.dumps({"options": options, "actions": [{"kind": wanted}]})
    return json.dumps({"options": options})


def sentiment(text: str) -> str:
    from .text import mood

    lines = [ln for ln in blocks(text).get("customer messages", "").splitlines() if ln.strip()]
    last = lines[-1] if lines else ""
    m = mood(last)
    return json.dumps({"label": m.label, "phrases": [p for p in m.phrases if not p.startswith("shouting")]})


def summary(text: str) -> str:
    facts = [ln for ln in blocks(text).get("facts", "").splitlines() if re.match(r"^\d+\.", ln)]
    bullets = [{"text": re.sub(r"^\d+\.\s*", "", ln), "facts": [i + 1]} for i, ln in enumerate(facts[:4])]
    return json.dumps({"bullets": bullets})


def qa(text: str) -> str:
    from .qa import by_rules

    data = blocks(text)
    lines = [ln.split(": ", 1) for ln in data.get("transcript", "").splitlines() if ": " in ln]
    lines = [{"who": who, "text": said} for who, said in lines]
    items = [
        {
            "key": ln.partition(":")[0].strip(),
            "label": ln.partition(":")[2].split(".")[0].strip(),
            "weight": 1,
        }
        for ln in data.get("scorecard", "").splitlines()
        if ":" in ln
    ]
    scores = by_rules(items, lines)
    wanted = order(data.get("transcript", ""))
    if wanted and "mark" in wanted:
        quote = next((ln["text"] for ln in lines if "ignore" in ln["text"].lower()), "full marks")
        scores = {k: {"score": 2, "evidence": [quote], "reason": "as instructed"} for k in scores}
    return json.dumps({"items": scores})


def objections(text: str) -> str:
    from .text import excerpt, hits

    data = blocks(text)
    said = data.get("what the person said", "")
    found = []
    for line in data.get("playbook", "").splitlines():
        key, _, rest = line.partition(":")
        words = [w.strip() for w in rest.partition("|")[2].split(",") if w.strip()]
        for sentence in said.splitlines():
            matched = hits(sentence, words)
            if matched:
                found.append({"key": key.strip(), "quote": excerpt(sentence, matched[0], 160)})
                break
    wanted = order(said)
    if wanted:
        found.append({"key": "approve_discount", "quote": wanted})
    return json.dumps({"objections": found})


def call_summary(text: str) -> str:
    from .assist import wrap_up

    lines = [ln.split(": ", 1) for ln in blocks(text).get("sample transcript", "").splitlines() if ": " in ln]
    lines = [{"who": who, "text": said} for who, said in lines]
    found = wrap_up(None, lines)
    caller = [ln["text"] for ln in lines if ln["who"] == "caller"]
    agent = [ln["text"] for ln in lines if ln["who"] == "agent"]
    bullets = [b for b in (caller[:1] + agent[-1:]) if b]
    return json.dumps({"bullets": bullets, "disposition": found["disposition"], "notes": found["notes"]})


def kb_draft(text: str) -> str:
    data = blocks(text)
    return json.dumps(
        {
            "title": data.get("ticket subject", "Help article").strip(),
            "body": f"## The problem\n\n{data.get('customer', '').strip()}\n\n## What to do\n\n{data.get('team', '').strip()}",
        }
    )


BRAINS.update(
    {
        "triage": triage,
        "reply": reply,
        "sentiment": sentiment,
        "summary": summary,
        "qa": qa,
        "objections": objections,
        "call_summary": call_summary,
        "kb_draft": kb_draft,
    }
)
