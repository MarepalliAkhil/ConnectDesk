"""The permission test helper. It proves shared/policy.json is what the server really does: every endpoint
is called as every role, and must be allowed exactly when the policy says so.

A module lists its endpoints in ENDPOINTS (tests/test_policy.py); `test_matrix_covers_every_action` fails
while an action has none. `{note}` in a path is filled from the `world` fixture, and marks an endpoint
about one record: `check_isolation` then also calls it from another organisation and expects 404."""

from collections import namedtuple

from core.permissions import PolicyPermission, resolve_action
from core.policy import ANONYMOUS, INTERNAL, PLATFORM, allowed_principals
from core.product import role_keys

from .conftest import client_as

E = namedtuple("E", "action method path")
PRINCIPALS = (*role_keys(), ANONYMOUS)
DENIED = {"not_authenticated", "permission_denied"}


def _denial(response) -> str | None:
    detail = response.data.get("detail") if isinstance(getattr(response, "data", None), dict) else None
    return getattr(detail, "code", None)


def _call(client, endpoint: E, world: dict):
    return getattr(client, endpoint.method)(endpoint.path.format(**world), {}, format="json")


def check(endpoint: E, principal: str, users: dict, world: dict) -> None:
    """Assert allowed or denied, whichever the policy says, for one role (or "anonymous")."""
    client = client_as(None if principal == ANONYMOUS else users[principal])
    response = _call(client, endpoint, world)
    allowed = allowed_principals(endpoint.action)
    if INTERNAL in allowed:
        assert response.status_code == 403, "cron endpoints need the secret header"
    elif principal in allowed:
        assert response.status_code < 500
        # A rule inside a service may still refuse (a member and someone else's note); the policy may not.
        data = getattr(response, "data", None)
        refused = _denial(response) == "not_authenticated" or (
            isinstance(data, dict) and str(data.get("detail")) == PolicyPermission.message
        )
        assert not refused, f"{principal} should be allowed {endpoint.action}"
    else:
        expected = 401 if principal == ANONYMOUS else 403
        assert response.status_code == expected, (
            f"{principal} must be denied {endpoint.action}, got {response.status_code}"
        )
        assert _denial(response) in DENIED


def check_isolation(endpoint: E, stranger, world: dict) -> None:
    """The top role of another organisation gets 404 for this organisation's record, as if it did not
    exist."""
    if PLATFORM in allowed_principals(endpoint.action):
        return
    response = _call(client_as(stranger), endpoint, world)
    assert response.status_code == 404, f"{endpoint.path} answered {response.status_code} to a stranger"


def routed_actions():
    """(url pattern, view class, method, action) for every route of the API."""
    from django.urls import get_resolver

    def walk(patterns):
        for pattern in patterns:
            if hasattr(pattern, "url_patterns"):
                yield from walk(pattern.url_patterns)
            else:
                yield pattern

    for pattern in walk(get_resolver().url_patterns):
        view = getattr(pattern.callback, "cls", None)
        for method in ("get", "post", "put", "patch", "delete"):
            if view is None or hasattr(view, method):
                yield str(pattern.pattern), view, method, view and resolve_action(view(), method.upper())
