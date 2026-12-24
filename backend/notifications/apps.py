import os
import sys

from django.apps import AppConfig


def serving_runserver(argv=None, environ=None) -> bool:
    """True in the process that actually serves requests under `manage.py runserver` (the autoreloader's
    child, or the only process with --noreload); never in tests, migrate, shells or production servers."""
    argv = sys.argv if argv is None else argv
    environ = os.environ if environ is None else environ
    if len(argv) < 2 or argv[1] != "runserver":
        return False
    return environ.get("RUN_MAIN") == "true" or "--noreload" in argv


class NotificationsConfig(AppConfig):
    name = "notifications"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        if serving_runserver():
            from .delivery import start_dev_worker

            start_dev_worker()
