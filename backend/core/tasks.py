"""Work triggered by a cron service through POST /api/internal/tick and /nightly.

A module adds its own work by having a `scheduled.py` with `tick(now)` and/or `nightly(now)`, each
returning a dict of counts. Every task must be idempotent and fast: the free server may be cold-starting.
One module's failure is logged and reported, and never stops the others.
"""

import logging
from importlib import import_module

from django.apps import apps
from django.utils import timezone
from django.utils.module_loading import module_has_submodule

log = logging.getLogger(__name__)


def module_hooks(submodule: str, attribute: str):
    """(app label, function) for every installed app whose `submodule` defines `attribute`."""
    for config in apps.get_app_configs():
        if module_has_submodule(config.module, submodule):
            hook = getattr(import_module(f"{config.name}.{submodule}"), attribute, None)
            if hook is not None:
                yield config.label, hook


def _run(kind: str, now) -> dict:
    out: dict = {}
    for label, hook in module_hooks("scheduled", kind):
        try:
            out.update(hook(now) or {})
        except Exception as exc:
            log.exception("%s task of %s failed", kind, label)
            out[f"{label}_error"] = type(exc).__name__
    return out


def run_tick(now=None) -> dict:
    now = now or timezone.now()
    return {"ran_at": now.isoformat(), "tasks": _run("tick", now)}


def run_nightly(now=None, *, demo_reset: str = "inline") -> dict:
    """demo_reset: "inline" (tests, manage.py) or "background" (the HTTP hook: answers within the cron
    service's 30-second limit while the rebuild finishes in a thread)."""
    from demo.reset import reset_demo_data, start_reset_in_background

    now = now or timezone.now()
    tasks = _run("nightly", now)
    # Last, because it rebuilds the demo organisation (only when DEMO_MODE is on).
    if demo_reset == "background":
        tasks["demo_reset"] = start_reset_in_background()
    else:
        tasks["demo_reset"] = "skipped" if reset_demo_data().get("skipped") else "done"
    return {"ran_at": now.isoformat(), "tasks": tasks}
