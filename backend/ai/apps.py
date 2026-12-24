from django.apps import AppConfig
from django.utils.module_loading import autodiscover_modules


class AiConfig(AppConfig):
    name = "ai"

    def ready(self) -> None:
        autodiscover_modules("ai_tools")  # every module registers its tools
