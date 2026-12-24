from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "core"

    def ready(self) -> None:
        # Fail at start-up (not on the first request) if the product or policy file is broken.
        from .policy import load_policy

        load_policy()
