"""shared/product.json: the one configuration file of a product (name, colours, roles, navigation,
features). No Django imports at the top, so config/settings.py can read it too."""

import json
import re
from functools import lru_cache
from pathlib import Path

SLUG_RE = re.compile(r"^[a-z][a-z0-9]{1,29}$")
ROLE_RE = re.compile(r"^[a-z][a-z0-9_]{1,19}$")
RESERVED_ROLES = {"any", "authenticated", "anonymous", "internal", "platform"}


class ProductConfigError(ValueError):
    pass


def validate(data: dict) -> dict:
    for key in ("name", "slug", "tagline", "roles", "nav", "features", "colors", "author", "assistant"):
        if key not in data:
            raise ProductConfigError(f"shared/product.json has no {key!r}.")
    if not SLUG_RE.match(data["slug"]):
        raise ProductConfigError(
            "slug must be 2 to 30 lower-case letters and digits, starting with a letter."
        )
    keys = [r["key"] for r in data["roles"]]
    if len(keys) < 2 or len(set(keys)) != len(keys):
        raise ProductConfigError("roles needs at least two different keys, the most powerful first.")
    for key in keys:
        if not ROLE_RE.match(key) or key in RESERVED_ROLES:
            raise ProductConfigError(f"{key!r} cannot be used as a role key.")
    if data.get("defaultInviteRole") not in keys:
        raise ProductConfigError("defaultInviteRole must be one of the roles.")
    for name, value in data["features"].items():
        if not isinstance(value, bool):
            raise ProductConfigError(f"Feature {name!r} must be true or false.")
    return data


@lru_cache(maxsize=4)
def load(path: str | Path) -> dict:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def get_product() -> dict:
    from django.conf import settings

    return load(settings.PRODUCT_PATH)


def role_keys() -> tuple[str, ...]:
    """Every role, the most powerful first. The order is the ranking (see at_least)."""
    return tuple(r["key"] for r in get_product()["roles"])


def role_label(key: str) -> str:
    return next((r["label"] for r in get_product()["roles"] if r["key"] == key), key)


def top_role() -> str:
    """The first role in the file: whoever creates an organisation gets it, and one must always remain."""
    return role_keys()[0]


def at_least(role: str, other: str) -> bool:
    """True when `role` is `other` or stands above it. Unknown roles are never at least anything."""
    keys = role_keys()
    return role in keys and other in keys and keys.index(role) <= keys.index(other)


def feature_on(name: str) -> bool:
    """A feature that the file does not list is off."""
    return get_product()["features"].get(name) is True
