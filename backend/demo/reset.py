"""Rebuild the demo data: delete the demo rows (demo/safety.py) and seed them again."""

import threading

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

_lock = threading.Lock()
# The latest background reset in this server process, for the Demo data box.
_last: dict = {"state": "idle", "finished_at": None, "message": ""}


def last_reset() -> dict:
    return {**_last, "state": "running" if _lock.locked() else _last["state"]}


def reset_demo_data() -> dict:
    """One transaction: either the demo is rebuilt, or nothing changed at all."""
    from core.audit import audit

    from .safety import delete_demo_data
    from .seed import seed_demo

    if not settings.DEMO_MODE:
        return {"skipped": True}
    with transaction.atomic():
        removed = delete_demo_data()
        created = seed_demo()
        audit(None, "demo.reset", removed=removed)
    return {"skipped": False, "removed": removed, "created": created}


def start_reset_in_background() -> str:
    """Start the reset in a thread and return at once ("started"), because the cron service stops waiting
    after 30 seconds. A lock keeps two resets from overlapping ("running")."""
    if not settings.DEMO_MODE:
        return "skipped"
    if not _lock.acquire(blocking=False):
        return "running"

    def work():
        try:
            reset_demo_data()
            _last.update(state="done", message="Demo data rebuilt.")
        except Exception as exc:  # shown in the Demo data box; the transaction was rolled back
            _last.update(state="failed", message=str(exc)[:500] or type(exc).__name__)
        finally:
            _last["finished_at"] = timezone.now().isoformat()
            connection.close()
            _lock.release()

    threading.Thread(target=work, name="demo-reset", daemon=True).start()
    return "started"
