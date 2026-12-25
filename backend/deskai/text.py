"""Rules about text that every Desk AI feature shares: sentences, phrases and sentiment.

Sentiment is a word list, kept small and readable on purpose: the phrases it finds are shown to the agent
as the reason, so a person can always see why."""

import re
from dataclasses import dataclass, field

SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")

ANGRY = [
    "unacceptable",
    "ridiculous",
    "worst",
    "furious",
    "fed up",
    "useless",
    "scam",
    "cheated",
    "disgusting",
    "pathetic",
    "angry",
    "lawyer",
    "consumer court",
    "never again",
    "rubbish",
    "shameful",
    "cancel everything",
    "how dare",
    "lodge a complaint",
    "file a complaint",
    "complaint against",
    "terrible service",
]
FRUSTRATED = [
    "still not",
    "still no",
    "again",
    "third time",
    "second time",
    "keeps",
    "nobody",
    "no one",
    "waiting",
    "frustrat",
    "annoy",
    "disappoint",
    "not happy",
    "not working",
    "doesn't work",
    "does not work",
    "how long",
    "no reply",
    "no response",
    "every day",
    "yet again",
    "already told",
    "already called",
    "for days",
    "since last week",
    "not resolved",
    "unhappy",
    "tired of",
]
POSITIVE = [
    "thank",
    "great",
    "perfect",
    "works now",
    "working now",
    "resolved",
    "appreciate",
    "happy",
    "excellent",
    "brilliant",
    "awesome",
    "lovely",
    "helpful",
    "glad",
    "much better",
    "all good",
    "fixed",
]
LABELS = ("positive", "neutral", "frustrated", "angry")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_RE.split(text or "") if s.strip()]


def contains(text: str, phrase: str) -> bool:
    if phrase.endswith(("frustrat", "annoy", "disappoint")):
        return phrase in text
    # "leak" also finds "leaks", "leaked" and "leaking"
    return re.search(rf"(?<![a-z]){re.escape(phrase)}(?:s|es|ed|ing)?(?![a-z])", text) is not None


def hits(text: str, phrases) -> list[str]:
    low = (text or "").lower()
    return [p for p in phrases if contains(low, p)]


def excerpt(text: str, phrase: str, width: int = 70) -> str:
    """The sentence of `text` that holds `phrase`, cut to about `width` characters."""
    for s in sentences(text):
        if contains(s.lower(), phrase):
            return s if len(s) <= width else s[: width - 1].rstrip() + "…"
    return phrase


@dataclass
class Mood:
    label: str = "neutral"
    score: float = 0.0
    phrases: list[str] = field(default_factory=list)


def mood(text: str) -> Mood:
    """One message's sentiment, with the phrases that decided it."""
    angry, frustrated, positive = hits(text, ANGRY), hits(text, FRUSTRATED), hits(text, POSITIVE)
    shouting = len(re.findall(r"\b[A-Z]{4,}\b", text or "")) >= 2 or "!!" in (text or "")
    score = 3 * len(angry) + 1.5 * len(frustrated) + (1.5 if shouting else 0) - 1.5 * len(positive)
    phrases = angry + frustrated + (["shouting (capitals or !!)"] if shouting else [])
    if angry and score >= 3:
        return Mood("angry", score, phrases)
    if score >= 1.5:
        return Mood("frustrated", score, phrases)
    if positive and not angry and not frustrated:
        return Mood("positive", score, positive)
    return Mood("neutral", score, phrases if score > 0 else [])


def words_of(text_in: str) -> list[str]:
    from kb.search import keywords

    return keywords(text_in, 30)
