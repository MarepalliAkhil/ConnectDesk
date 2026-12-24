"""The only place the AI adapter talks to the network.

`AI_ALLOW_NETWORK=false` (always in tests) makes every call fail before a socket is opened, so a test that
would call out fails loudly. Keys travel only in headers or the provider's URL here; they are never
logged, stored, put in an error message or returned.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Iterator

from django.conf import settings

from .base import ProviderError


class NetworkBlocked(ProviderError):
    pass


ATTEMPTS: list[str] = []  # hosts asked for while blocked (tests read it)


def _check(url: str) -> None:
    if not getattr(settings, "AI_ALLOW_NETWORK", True):
        host = url.split("/")[2] if "//" in url else url
        ATTEMPTS.append(host)
        raise NetworkBlocked(f"Outbound AI call to {host} blocked (AI_ALLOW_NETWORK is off).")


def _secret_free(text: str) -> str:
    from ..safety import scrub_secrets

    return scrub_secrets(text)


def post_json(url: str, payload: dict, headers: dict, *, timeout: float) -> dict:
    _check(url)
    request = urllib.request.Request(  # noqa: S310 - https URLs built from fixed provider bases
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise ProviderError(f"Provider answered {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise ProviderError(_secret_free(f"Provider unreachable: {type(exc).__name__}")) from None


def post_sse(url: str, payload: dict, headers: dict, *, timeout: float) -> Iterator[dict]:
    """Server-sent events, one JSON object per `data:` line."""
    _check(url)
    request = urllib.request.Request(  # noqa: S310
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            for raw in response:
                line = raw.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                try:
                    yield json.loads(data)
                except ValueError:
                    continue
    except urllib.error.HTTPError as exc:
        raise ProviderError(f"Provider answered {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ProviderError(f"Provider unreachable: {type(exc).__name__}") from None
