"""Provider adapter: one interface for chat (tool calls, streaming)."""

from django.conf import settings

from .base import ChatResult, Message, NotConfigured, Provider, ProviderError, StreamEvent, ToolCall, ToolSpec

__all__ = [
    "ChatResult",
    "Message",
    "NotConfigured",
    "Provider",
    "ProviderError",
    "StreamEvent",
    "ToolCall",
    "ToolSpec",
    "chat_provider",
    "chat_model",
]


def _make(name: str) -> Provider:
    if name == "anthropic":
        from .anthropic import AnthropicProvider

        return AnthropicProvider()
    if name == "gemini":
        from .gemini import GeminiProvider

        return GeminiProvider()
    if name == "openai-compatible":
        from .openai_compat import OpenAICompatibleProvider

        return OpenAICompatibleProvider()
    from .fake import FakeProvider

    return FakeProvider()


def chat_provider() -> Provider:
    return _make(settings.AI_PROVIDER)


def chat_model() -> str:
    return settings.AI_CHAT_MODEL or ("fake-chat" if settings.AI_PROVIDER == "fake" else "")
