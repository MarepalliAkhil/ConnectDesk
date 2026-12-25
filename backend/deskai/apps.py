from django.apps import AppConfig


class DeskAIConfig(AppConfig):
    name = "deskai"
    verbose_name = "Desk AI"

    def ready(self):
        from . import actions, fake_brain  # noqa: F401 - registers the cards and the fake model's answers
