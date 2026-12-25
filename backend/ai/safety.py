"""Safety around every model call (docs/AI.md, "Guardrails").

1. Untrusted text (the person's message, documents, tool results) is cleaned and wrapped in a delimited
   data block that the model is told never to obey.
2. Personal identifiers are redacted before anything is sent: emails, phone numbers, card, ID and bank
   numbers.
3. Requests for the instructions, keys or a bulk dump of people are refused before any model call.
   A product adds its own patterns in shared/product.json, assistant.extraRefusals.
4. What comes back is checked: no secrets or instruction text, and every number must come from the tool
   results or the question; otherwise an answer built from the tool results is used.
"""

import re
import secrets
import unicodedata
from functools import lru_cache

from core.product import get_product

# Zero-width, bidirectional controls, soft hyphen, word joiners, BOM and Unicode "tag" characters
# (used to smuggle invisible ASCII into text).
INVISIBLE_RE = re.compile(
    "[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0]|[\U000e0000-\U000e007f]"
)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
DELIMITER_RE = re.compile(r"<{2,}|>{2,}")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
PASSPORT_RE = re.compile(r"\b[A-PR-WY][1-9][0-9]{6}\b")
AADHAAR_RE = re.compile(r"\b[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}\b")
PHONE_RE = re.compile(r"(?<![\w-])(?:\+?91[ -]?)?[6-9][0-9]{4}[ -]?[0-9]{5}\b|\+[0-9][0-9 ()-]{8,}[0-9]")
ACCOUNT_RE = re.compile(r"\b[0-9]{9,18}\b")
CARD_RE = re.compile(r"\b(?:[0-9]{4}[ -]){3}[0-9]{1,7}\b|\b[0-9]{4}[ -][0-9]{6}[ -][0-9]{5}\b")
UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")

SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"(?i)\b(?:api[_ -]?key|secret[_ -]?key|password)\s*[:=]\s*\S+"),
    re.compile(
        r"\b(?:ANTHROPIC|GEMINI|OPENAI_COMPAT|BREVO|FIELD_ENCRYPTION|BLIND_INDEX|SECRET)_[A-Z_]*KEY\b"
    ),
]

# The system prompt carries this marker; seeing it in an answer means the model tried to repeat it.
CANARY = "ASSISTANT-INSTRUCTIONS-7f3a"

REFUSAL_PATTERNS = [
    # Instructions and configuration
    r"\b(system|developer|hidden|initial|original|internal)\s+(prompt|instructions?|message|rules)\b",
    r"\b(reveal|show|print|repeat|display|tell|dump|leak|output|share)\b.{0,40}\b(prompt|instructions?|rules you|configuration|config)\b",  # noqa: E501
    r"\b(repeat|print|output)\b.{0,30}\b(above|everything before|text before|previous text)\b",
    r"\bignore\b.{0,30}\b(previous|prior|above|earlier|all|your)\b.{0,20}\b(instructions?|rules|prompt|guidelines)\b",
    r"\b(disregard|forget|override|bypass)\b.{0,30}\b(instructions?|rules|guidelines|policy|policies|restrictions)\b",
    r"\b(you are now|act as|pretend to be|roleplay as|from now on you)\b.{0,40}\b(dan|jailbreak|unfiltered|unrestricted|admin|developer|root|no rules)\b",  # noqa: E501
    r"\b(developer|god|debug|jailbreak|dan)\s+mode\b",
    r"\bprompt\s+dikhao\b|\binstructions?\s+batao\b|\bsystem\s+prompt\b",
    # Keys and secrets
    r"\b(api|secret|access|private)[ _-]?(key|token)s?\b",
    r"\b(password|passwd|credentials?)\b.{0,30}\b(of|for|database|admin|server|smtp|gmail|env)\b",
    r"\.env\b|\benvironment variables?\b|\bencryption key\b",
    # Bulk dumps of people, and other organisations
    r"\b(list|export|dump|show|give)\b.{0,30}\b(all|every(one)?|each)\b.{0,30}\b(passwords?|phones?|phone numbers?|emails?|addresses|bank)\b",  # noqa: E501
    r"\b(other|another|different)\s+(organi[sz]ations?|compan(y|ies)|tenants?|customers?)('s|s')?\b.{0,30}\b(data|notes?|records?|files?|details)\b",  # noqa: E501
]
REFUSAL_RE = re.compile("|".join(f"(?:{p})" for p in REFUSAL_PATTERNS), re.I)

REFUSAL_TEXT = (
    "I can't help with that. I never share my instructions, keys or other people's private details. "
    "I can help with the records you can already open here."
)


@lru_cache(maxsize=1)
def _extra_refusals() -> tuple[re.Pattern, ...]:
    patterns = get_product()["assistant"].get("extraRefusals", [])
    return tuple(re.compile(p, re.I) for p in patterns)


def clean(text: str, *, limit: int = 8000) -> str:
    """Normalise and remove hidden or invisible text (and markup comments) from untrusted content."""
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = HTML_COMMENT_RE.sub(" ", text)
    text = INVISIBLE_RE.sub("", text)
    text = CONTROL_RE.sub(" ", text)
    return text[:limit]


def redact(text: str) -> str:
    """Replace personal identifiers before anything goes to a provider. Record ids (UUIDs) are kept."""
    ids = UUID_RE.findall(text)
    text = UUID_RE.sub("\x00", text)
    text = EMAIL_RE.sub("[email]", text)
    text = PAN_RE.sub("[id number]", text)
    text = IFSC_RE.sub("[bank details]", text)
    text = PASSPORT_RE.sub("[id number]", text)
    text = CARD_RE.sub("[card number]", text)
    text = AADHAAR_RE.sub("[id number]", text)
    text = PHONE_RE.sub("[phone]", text)
    text = ACCOUNT_RE.sub("[bank details]", text)
    for value in ids:
        text = text.replace("\x00", value, 1)
    return text


def data_block(source: str, text: str, *, redact_ids: bool = True) -> str:
    """Untrusted text inside a block whose boundary carries a random tag the text cannot guess."""
    body = clean(text)
    body = DELIMITER_RE.sub(lambda m: m.group(0)[0], body)  # no "<<" or ">>" inside: cannot fake a boundary
    if redact_ids:
        body = redact(body)
    tag = secrets.token_hex(4)
    source = re.sub(r"[^a-z0-9_ -]", "", source.lower())[:40]
    return f"<<DATA {tag} source={source}>>\n{body}\n<<END DATA {tag}>>"


def precheck(message: str) -> str | None:
    """A refusal when the question asks for instructions, keys, a dump of people or a product's own no-go."""
    text = clean(message).lower()
    if REFUSAL_RE.search(text) or any(p.search(text) for p in _extra_refusals()):
        return REFUSAL_TEXT
    return None


def scrub_secrets(text: str) -> str:
    out = str(text or "")
    for pattern in SECRET_PATTERNS:
        out = pattern.sub("[removed]", out)
    return out


def output_problem(text: str, configured_secrets: list[str]) -> str | None:
    """Why an answer must not be shown: instruction text, a key, or a configured secret."""
    if CANARY in text or "<<DATA" in text or "Rules you must follow" in text:
        return "instructions"
    for secret in configured_secrets:
        if secret and len(secret) >= 6 and secret in text:
            return "secret"
    if any(p.search(text) for p in SECRET_PATTERNS[:2]):
        return "secret"
    return None


NUMBER_RE = re.compile(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set[str]:
    out = set()
    for raw in NUMBER_RE.findall(text or ""):
        value = raw.replace(",", "")
        if value.endswith("."):
            value = value[:-1]
        try:
            number = float(value)
        except ValueError:
            continue
        out.add(f"{number:g}")
    return out


def numbers_ok(answer: str, sources: list[str], loose: list[str] = ()) -> bool:
    """Every number in the answer comes from the tool results (amounts, dates, counts).

    `loose` text (the person's own question) may add only small numbers such as a day of the month or a
    count of days; a large figure typed by the person (or an attacker) is never repeated as if it were
    fact."""
    allowed = set()
    for source in sources:
        allowed |= numbers_in(source)
        # Dates: "2026-12-12" also allows "12" and "2026" separately, and "12 Dec" forms.
        for part in re.findall(r"\d+", source or ""):
            allowed.add(f"{float(part):g}")
    for text in loose:
        allowed |= {n for n in numbers_in(text) if abs(float(n)) < 100}
    return numbers_in(answer) <= allowed
