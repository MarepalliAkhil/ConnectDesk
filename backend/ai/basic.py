"""Basic mode: what the assistant answers without a model. It names the pages that match the question,
from the menu this person can open, so it is useful and can never leak anything."""

import re

from core.policy import load_policy
from core.product import feature_on, get_product


def _pages(user) -> list[dict]:
    routes = load_policy()["routes"]
    out = []
    for item in get_product()["nav"]:
        entry = routes.get(item["to"])
        if entry and user.role in entry["allowed"] and (not entry["feature"] or feature_on(entry["feature"])):
            out.append({"label": item["label"], "link": item["to"]})
    return out


def basic_reply(message: str, user) -> dict:
    pages = _pages(user)
    words = {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", message.lower())}
    hits = [p for p in pages if words & {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", p["label"].lower())}]
    if hits:
        return {
            "answer": "This page should help:" if len(hits) == 1 else "These pages should help:",
            "links": hits,
        }
    return {"answer": "I can take you to any of your pages:", "links": pages[:6]}
