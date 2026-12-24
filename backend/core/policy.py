"""Loads shared/policy.json, the single source of truth for permissions.

Anything not listed is denied. Tokens: "any" (everyone, anonymous included), "authenticated" (every role
in shared/product.json), "anonymous" (signed-out visitors only), "internal" (cron calls with the secret
header), "platform" (the operator's own account). An entry can name a `feature`: while that feature is off
in shared/product.json, nobody is allowed.

`actions` say what a role may do and `scopes` how much it sees while doing it (all teams, or its own).
"""

import json
from functools import lru_cache

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .product import feature_on, get_product, role_keys

ANONYMOUS = "anonymous"
INTERNAL = "internal"
PLATFORM = "platform"
SPECIAL = (INTERNAL, PLATFORM)


def expand(tokens: list[str], roles: tuple[str, ...]) -> frozenset[str]:
    out: set[str] = set()
    for token in tokens:
        if token == "any":
            out.update((*roles, ANONYMOUS))
        elif token == "authenticated":
            out.update(roles)
        elif token in roles or token in (ANONYMOUS, *SPECIAL):
            out.add(token)
        else:
            raise ImproperlyConfigured(f"Unknown policy token: {token!r}")
    for token in SPECIAL:
        if token in out and len(out) > 1:
            raise ImproperlyConfigured(f"{token!r} cannot be combined with other tokens.")
    return frozenset(out)


def validate(data: dict, roles: tuple[str, ...], features: set[str]) -> dict:
    if data.get("default") != "deny":
        raise ImproperlyConfigured("Policy default must be 'deny'.")
    out: dict[str, dict] = {"actions": {}, "routes": {}, "scopes": {}}
    for section in out:
        for name, spec in data.get(section, {}).items():
            if not spec.get("roles"):
                raise ImproperlyConfigured(f"{section} {name} has no roles.")
            feature = spec.get("feature")
            if feature and feature not in features:
                raise ImproperlyConfigured(f"{name} needs feature {feature!r}, not in shared/product.json.")
            out[section][name] = {"allowed": expand(spec["roles"], roles), "feature": feature}
    return out


@lru_cache(maxsize=1)
def load_policy() -> dict:
    with open(settings.POLICY_PATH, encoding="utf-8") as fh:
        return validate(json.load(fh), role_keys(), set(get_product()["features"]))


def allowed_principals(action: str | None) -> frozenset[str]:
    entry = load_policy()["actions"].get(action) if action else None
    if entry is None or (entry["feature"] and not feature_on(entry["feature"])):
        return frozenset()
    return entry["allowed"]


def can(user, action: str) -> bool:
    """Whether this signed-in person, in their current organisation, may do `action`."""
    role = getattr(user, "role", "")
    return bool(role) and role in allowed_principals(action)


def in_scope(user, scope: str) -> bool:
    """Whether this person's role has a wider view named under `scopes` in the policy. Unknown: no."""
    entry = load_policy()["scopes"].get(scope)
    return bool(entry) and bool(getattr(user, "role", "")) and user.role in entry["allowed"]
