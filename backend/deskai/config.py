# ruff: noqa: E501  (word lists and sample lines read best one per line)
"""Desk AI settings: which features are on, which model (or none), triage thresholds and categories."""

from contextlib import contextmanager
from contextvars import ContextVar

from django.conf import settings as django_settings
from rest_framework.exceptions import ValidationError

from core.audit import audit

from .models import DeskAISettings

FEATURES = {
    "assist": "Agent assist: summary, replies, sentiment, next steps, call help",
    "triage": "Smart triage and duplicate detection",
    "qa": "Quality pre-scores",
    "coaching": "Sales coaching: lead scores and objections",
    "insights": "Insights for supervisors",
    "kb": "Article drafts from solved tickets",
}

CATEGORIES = {
    "connection": (
        "Connection or outage",
        "Support",
        "no internet, not connecting, connection, dropping, drops, disconnect, offline, outage, wifi, wi-fi, signal, router, modem, red light, lights, down",
    ),
    "speed": ("Slow speed", "Support", "slow, speed, buffering, lag, lagging, mbps, latency, ping"),
    "billing": (
        "Billing and payments",
        "Billing",
        "bill, invoice, charge, payment, refund, paid, pay, tax, gst, amount, overcharge, debit, deducted, receipt, twice, discount code, coupon, promo code",
    ),
    "plan": (
        "Plans and upgrades",
        "Sales",
        "plan, upgrade, downgrade, offer, pricing, package, new connection, quote, faster plan, price of",
    ),
    "moving": (
        "Moving or installation",
        "Support",
        "moving, shifting, relocate, new address, install, installation, technician, engineer visit, new flat",
    ),
    "account": (
        "Account and login",
        "Support",
        "password, login, log in, sign in, account locked, otp, username, change my email",
    ),
    "delivery": (
        "Order and delivery",
        "Support",
        "order, delivery, delivered, shipping, courier, tracking, dispatch, not arrived, parcel, where is my",
    ),
    "damaged": (
        "Damaged or faulty item",
        "Support",
        "damaged, broken, crack, dent, faulty, defect, scratch, chipped, leak, warped, peeling, loose, wobbly, not sealing, gasket, unsafe, warranty",
    ),
    "returns": ("Returns and exchanges", "Support", "return, exchange, replace, replacement, send it back"),
    "wholesale": (
        "Bulk and business orders",
        "Sales",
        "bulk, wholesale, hotel, restaurant, cafe, catering, dozen, quantity, corporate, gifting, for our staff, our logo, employees, business price",
    ),
    "product": (
        "Product questions",
        "Support",
        "how to use, care, dishwasher, induction, non-stick, season, which size, suitable, oven safe, material",
    ),
}
BUSINESS_CATEGORIES = {
    "bluekite": ["connection", "speed", "billing", "plan", "moving", "account"],
    "marigold": ["delivery", "damaged", "returns", "billing", "wholesale", "product"],
}


def category_rows(keys=None) -> list[dict]:
    return [
        {
            "key": k,
            "label": CATEGORIES[k][0],
            "team": CATEGORIES[k][1],
            "keywords": [w.strip() for w in CATEGORIES[k][2].split(",")],
        }
        for k in (keys or CATEGORIES)
    ]


# Inside `remembered()` (the demo seed), each organisation's settings and playbook are read once. Pages
# never use it: they always read the current row.
_MEMO: ContextVar[dict | None] = ContextVar("deskai_memo", default=None)


@contextmanager
def remembered():
    token = _MEMO.set({})
    try:
        yield
    finally:
        _MEMO.reset(token)


def memo(key, make):
    store = _MEMO.get()
    if store is None:
        return make()
    if key not in store:
        store[key] = make()
    return store[key]


def get_settings(org) -> DeskAISettings:
    return memo(("settings", org.pk), lambda: DeskAISettings.objects.for_org(org).get_or_create()[0])


def feature_on(org, feature: str) -> bool:
    return get_settings(org).features.get(feature, True) is not False


def categories(org) -> list[dict]:
    return get_settings(org).categories or category_rows()


def provider_choices() -> list[dict]:
    from ai.control import provider_configured

    name = django_settings.AI_PROVIDER
    env = {"value": "env", "label": f"Server's AI provider: {name}", "ready": provider_configured()}
    return [{"value": "rules", "label": "No AI: rules only", "ready": True}, env]


def settings_dict(s: DeskAISettings) -> dict:
    return {
        "features": {k: s.features.get(k, True) is not False for k in FEATURES},
        "feature_labels": FEATURES,
        "provider": s.provider,
        "providers": provider_choices(),
        "preselect_at": s.preselect_at,
        "queue_below": s.queue_below,
        "auto_apply": s.auto_apply,
        "auto_apply_at": s.auto_apply_at,
        "daily_calls": s.daily_calls,
        "categories": categories(s.org),
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


def _number(errors, data, key, low, high):
    value = data[key]
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        errors[key] = f"Use a whole number from {low} to {high}."
        return None
    return value


def _categories(value, org) -> list[dict]:
    from teams.services import teams

    names = {t.name.lower() for t in teams(org)}
    if not isinstance(value, list) or not 1 <= len(value) <= 30:
        raise ValidationError({"categories": "Give 1 to 30 categories."})
    out, keys = [], set()
    for row in value:
        if not isinstance(row, dict):
            raise ValidationError({"categories": "Each category needs a key, a label, a team and keywords."})
        key = str(row.get("key", "")).strip().lower().replace(" ", "_")[:40]
        label = str(row.get("label", "")).strip()[:60]
        team = str(row.get("team", "")).strip()
        words = row.get("keywords")
        if not key or not label or key in keys:
            raise ValidationError({"categories": "Each category needs its own key and a label."})
        if team.lower() not in names:
            raise ValidationError({"categories": f"There is no team called {team or '(none)'}."})
        if not isinstance(words, list) or not words or any(not isinstance(w, str) for w in words):
            raise ValidationError({"categories": f"{label}: give at least one keyword."})
        keys.add(key)
        out.append(
            {
                "key": key,
                "label": label,
                "team": team,
                "keywords": [w.strip().lower()[:40] for w in words if w.strip()][:40],
            }
        )
    return out


def update_settings(org, data: dict, actor, request=None) -> DeskAISettings:
    s = get_settings(org)
    errors, changed = {}, []
    for key in data:
        if key == "features":
            value = data[key]
            if not isinstance(value, dict) or any(
                k not in FEATURES or not isinstance(v, bool) for k, v in value.items()
            ):
                errors[key] = f"Give true or false for each of: {', '.join(FEATURES)}."
            else:
                s.features = {**s.features, **value}
                changed.append(key)
        elif key == "provider":
            if data[key] not in ("env", "rules"):
                errors[key] = "Choose env or rules."
            else:
                s.provider = data[key]
                changed.append(key)
        elif key in ("preselect_at", "queue_below", "auto_apply_at"):
            value = _number(errors, data, key, 0, 100)
            if value is not None:
                setattr(s, key, value)
                changed.append(key)
        elif key == "daily_calls":
            value = _number(errors, data, key, 0, 1_000_000)
            if value is not None:
                s.daily_calls = value
                changed.append(key)
        elif key == "auto_apply":
            if not isinstance(data[key], bool):
                errors[key] = "Use true or false."
            else:
                s.auto_apply = data[key]
                changed.append(key)
        elif key == "categories":
            try:
                s.categories = _categories(data[key], org)
                changed.append(key)
            except ValidationError as exc:
                errors.update(exc.detail)
    if not errors and s.queue_below > s.preselect_at:
        errors["queue_below"] = "The triage queue must start below the level that is ticked beforehand."
    if errors:
        raise ValidationError(errors)
    if changed:
        s.updated_by = actor
        s.save()
        audit(request, "deskai.settings_changed", actor=actor, org=org, changed=sorted(set(changed)))
    return s
