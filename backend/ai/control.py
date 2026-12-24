"""Switches, caps, budget and the circuit breaker.

`gate(user, agent)` answers one question before any model call: may this person use the model now? Any
"no" sends the turn to the assistant's rule-based basic mode, silently.
"""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone

from core.product import get_product

from .agents import AGENTS
from .models import AICall, AIConsent, AISettings, Outcome

BREAKER_FAILS = "ai:breaker:failures"
BREAKER_OPEN = "ai:breaker:open_until"
NOT_COUNTED = (Outcome.OFF, Outcome.AGENT_OFF, Outcome.CONSENT, Outcome.NO_AGENT, Outcome.BREAKER)

EDITABLE = {
    "enabled": bool,
    "agents": dict,
    "per_user_daily_requests": (int, 0, 10_000),
    "org_daily_requests": (int, 0, 1_000_000),
    "monthly_budget": (Decimal, Decimal("0"), Decimal("10000000")),
    "timeout_seconds": (int, 2, 120),
    "retries": (int, 0, 3),
    "breaker_failures": (int, 1, 50),
    "breaker_cooldown_seconds": (int, 10, 86_400),
    "max_tool_calls": (int, 1, 8),
    "max_output_tokens": (int, 64, 4000),
    "memory_turns": (int, 0, 20),
}


def get_settings(org) -> AISettings:
    obj, _ = AISettings.objects.for_org(org).get_or_create()
    return obj


def settings_dict(s: AISettings) -> dict:
    return {
        "enabled": s.enabled,
        "agents": {a: bool(s.agents.get(a)) for a in AGENTS},
        "per_user_daily_requests": s.per_user_daily_requests,
        "org_daily_requests": s.org_daily_requests,
        "monthly_budget": str(s.monthly_budget),
        "timeout_seconds": s.timeout_seconds,
        "retries": s.retries,
        "breaker_failures": s.breaker_failures,
        "breaker_cooldown_seconds": s.breaker_cooldown_seconds,
        "max_tool_calls": s.max_tool_calls,
        "max_output_tokens": s.max_output_tokens,
        "memory_turns": s.memory_turns,
        "currency": get_product().get("currency", ""),
        "provider": settings.AI_PROVIDER,
        "chat_model": settings.AI_CHAT_MODEL or ("fake-chat" if settings.AI_PROVIDER == "fake" else ""),
        "provider_key": "set" if provider_configured() else "missing",
        "budget_shutoff_month": s.budget_shutoff_month,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


def update_settings(org, data: dict, actor, request=None) -> AISettings:
    from rest_framework.exceptions import ValidationError

    from core.audit import audit

    s = get_settings(org)
    errors, changed = {}, []
    for key, value in data.items():
        rule = EDITABLE.get(key)
        if rule is None:
            continue
        if rule is bool:
            if not isinstance(value, bool):
                errors[key] = "Use true or false."
                continue
            new = value
        elif rule is dict:
            if not isinstance(value, dict) or any(
                k not in AGENTS or not isinstance(v, bool) for k, v in value.items()
            ):
                errors[key] = f"Give true or false for each of: {', '.join(AGENTS)}."
                continue
            new = {**s.agents, **value}
        else:
            kind, low, high = rule
            try:
                new = kind(str(value))
            except (ValueError, ArithmeticError):
                errors[key] = "Use a number."
                continue
            if not low <= new <= high:
                errors[key] = f"Use a value from {low} to {high}."
                continue
        if getattr(s, key) != new:
            setattr(s, key, new)
            changed.append(key)
    if errors:
        raise ValidationError(errors)
    if "monthly_budget" in changed:
        s.budget_shutoff_month = ""  # a new cap lifts this month's automatic shut-off
    if changed:
        s.updated_by = actor
        s.save()
        audit(request, "ai.settings_changed", actor=actor, org=org, changed=sorted(changed))
    return s


def provider_configured() -> bool:
    name = settings.AI_PROVIDER
    if name == "fake":
        return True
    if name == "anthropic":
        return bool(settings.ANTHROPIC_API_KEY and settings.AI_CHAT_MODEL)
    if name == "gemini":
        return bool(settings.GEMINI_API_KEY and settings.AI_CHAT_MODEL)
    return bool(settings.OPENAI_COMPAT_API_KEY and settings.OPENAI_COMPAT_BASE_URL and settings.AI_CHAT_MODEL)


def configured_secrets() -> list[str]:
    return [
        v
        for v in (
            settings.ANTHROPIC_API_KEY,
            settings.GEMINI_API_KEY,
            settings.OPENAI_COMPAT_API_KEY,
            settings.EMAIL_HOST_PASSWORD,
            settings.BREVO_API_KEY,
            settings.INTERNAL_TICK_SECRET,
            settings.SECRET_KEY,
        )
        if v
    ]


# ---------------------------------------------------------------- consent
def consent_state(user) -> dict:
    row = AIConsent.objects.filter(user=user).first() if user and user.is_authenticated else None
    accepted = bool(row and row.withdrawn_at is None and row.version == settings.AI_CONSENT_VERSION)
    return {
        "accepted": accepted,
        "version": settings.AI_CONSENT_VERSION,
        "accepted_at": row.accepted_at.isoformat() if accepted else None,
        "notice": f"{get_product()['assistant']['name']} uses an AI service. "
        "Don't share sensitive personal details.",
    }


def give_consent(user, request=None) -> AIConsent:
    from core.audit import audit

    row = AIConsent.objects.create(user=user, version=settings.AI_CONSENT_VERSION)
    audit(request, "ai.consent_given", actor=user, target=user, version=row.version)
    return row


def withdraw_consent(user, request=None) -> int:
    from core.audit import audit

    n = AIConsent.objects.filter(user=user, withdrawn_at__isnull=True).update(withdrawn_at=timezone.now())
    audit(request, "ai.consent_withdrawn", actor=user, target=user)
    return n


# ---------------------------------------------------------------- caps and budget
def month_spend(org=None, now=None) -> Decimal:
    """Estimated spending this month: one organisation's, or everyone's when `org` is None."""
    now = now or timezone.now()
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    calls = AICall.objects.for_org(org) if org else AICall.everything.all()
    return Decimal(calls.filter(created_at__gte=start).aggregate(s=Sum("cost"))["s"] or 0)


def estimate_cost(input_tokens: int, output_tokens: int) -> Decimal:
    price_in = Decimal(str(settings.AI_PRICE_INPUT_PER_MTOK))
    price_out = Decimal(str(settings.AI_PRICE_OUTPUT_PER_MTOK))
    cost = (Decimal(input_tokens) * price_in + Decimal(output_tokens) * price_out) / Decimal(1_000_000)
    return cost.quantize(Decimal("0.0001"))


def gate(user, agent: str | None, s: AISettings, now=None) -> str | None:
    """None when the model may be used; otherwise the Outcome that sends this turn to basic mode."""
    now = now or timezone.now()
    if not s.enabled or not provider_configured():
        return Outcome.OFF
    if agent is None:
        return Outcome.NO_AGENT
    if not s.agents.get(agent):
        return Outcome.AGENT_OFF
    if not consent_state(user)["accepted"]:
        return Outcome.CONSENT
    if breaker_open(now):
        return Outcome.BREAKER
    month = now.strftime("%Y-%m")
    if s.budget_shutoff_month == month:
        return Outcome.BUDGET
    if month_spend(now=now) >= Decimal(settings.AI_PLATFORM_MONTHLY_BUDGET):
        return Outcome.BUDGET  # the operator's own cap over every organisation
    if month_spend(s.org, now) >= s.monthly_budget:
        shut_off(s, month)
        return Outcome.BUDGET
    today = AICall.objects.for_org(s.org).filter(created_at__gte=now - timedelta(hours=24))
    today = today.exclude(outcome__in=NOT_COUNTED)
    if today.filter(user=user).count() >= s.per_user_daily_requests:
        return Outcome.USER_CAP
    if today.count() >= s.org_daily_requests:
        return Outcome.ORG_CAP
    return None


def shut_off(s: AISettings, month: str) -> None:
    """The monthly cap was reached: stop using the model until next month (or a new cap), audited once."""
    from core.audit import audit

    if s.budget_shutoff_month != month:
        AISettings.objects.for_org(s.org).update(budget_shutoff_month=month)
        s.budget_shutoff_month = month
        audit(None, "ai.budget_shutoff", org=s.org, month=month)


# ---------------------------------------------------------------- circuit breaker
def breaker_open(now=None) -> bool:
    until = cache.get(BREAKER_OPEN)
    return bool(until and until > (now or timezone.now()).timestamp())


def record_failure(s: AISettings, now=None) -> None:
    now = now or timezone.now()
    fails = (cache.get(BREAKER_FAILS) or 0) + 1
    cache.set(BREAKER_FAILS, fails, 3600)
    if fails >= s.breaker_failures:
        cache.set(BREAKER_OPEN, now.timestamp() + s.breaker_cooldown_seconds, s.breaker_cooldown_seconds + 60)
        cache.delete(BREAKER_FAILS)


def record_success() -> None:
    cache.delete(BREAKER_FAILS)


def reset_breaker() -> None:
    cache.delete(BREAKER_FAILS)
    cache.delete(BREAKER_OPEN)
