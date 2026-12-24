"""The provider interface . Every provider speaks this shape; the rest of the app never sees a
vendor format. Messages carry plain text; tool calls and results are structured."""

from collections.abc import Iterator
from dataclasses import dataclass, field


class ProviderError(RuntimeError):
    """Any failure talking to a provider (network, timeout, bad answer). The orchestrator falls back."""


class NotConfigured(ProviderError):
    """The provider was chosen but its key or model is missing."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Message:
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str = ""
    name: str = ""  # tool name, for role "tool"


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict  # JSON schema (object)


@dataclass
class ChatResult:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


@dataclass
class StreamEvent:
    kind: str  # "text" | "done"
    text: str = ""
    result: ChatResult | None = None


class Provider:
    name = "base"

    def chat(
        self, messages: list[Message], tools: list[ToolSpec], *, model: str, max_tokens: int, timeout: float
    ) -> ChatResult:
        raise NotImplementedError

    def stream(
        self, messages: list[Message], tools: list[ToolSpec], *, model: str, max_tokens: int, timeout: float
    ) -> Iterator[StreamEvent]:
        """Default: one chat call, then the text in small pieces. Providers with real streaming override."""
        result = self.chat(messages, tools, model=model, max_tokens=max_tokens, timeout=timeout)
        for piece in split_for_stream(result.text):
            yield StreamEvent("text", piece)
        yield StreamEvent("done", result=result)


def split_for_stream(text: str, size: int = 24) -> list[str]:
    words = text.split(" ")
    out, piece = [], ""
    for word in words:
        piece = f"{piece} {word}" if piece else word
        if len(piece) >= size:
            out.append(piece + " ")
            piece = ""
    if piece:
        out.append(piece)
    return out


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0
