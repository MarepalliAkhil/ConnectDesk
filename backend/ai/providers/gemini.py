"""Google Gemini (generateContent) without an SDK. Key: GEMINI_API_KEY."""

from django.conf import settings

from .base import ChatResult, Message, NotConfigured, Provider, ProviderError, ToolCall, ToolSpec
from .http import post_json

BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _key() -> str:
    if not settings.GEMINI_API_KEY:
        raise NotConfigured("Set GEMINI_API_KEY in backend/.env.")
    return settings.GEMINI_API_KEY


def _contents(messages: list[Message]) -> tuple[str, list[dict]]:
    system = "\n\n".join(m.content for m in messages if m.role == "system")
    contents = []
    for m in messages:
        if m.role == "system":
            continue
        if m.role == "tool":
            contents.append(
                {
                    "role": "user",
                    "parts": [{"functionResponse": {"name": m.name, "response": {"content": m.content}}}],
                }
            )
        elif m.role == "assistant":
            parts = [{"text": m.content}] if m.content else []
            parts += [{"functionCall": {"name": c.name, "args": c.arguments}} for c in m.tool_calls]
            contents.append({"role": "model", "parts": parts or [{"text": ""}]})
        else:
            contents.append({"role": "user", "parts": [{"text": m.content}]})
    return system, contents


class GeminiProvider(Provider):
    name = "gemini"

    def chat(self, messages, tools: list[ToolSpec], *, model, max_tokens, timeout):
        if not model:
            raise NotConfigured("Set AI_CHAT_MODEL (a Gemini model name) in backend/.env.")
        system, contents = _contents(messages)
        payload = {"contents": contents, "generationConfig": {"maxOutputTokens": max_tokens}}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        {"name": t.name, "description": t.description, "parameters": t.parameters}
                        for t in tools
                    ]
                }
            ]
        data = post_json(
            f"{BASE}/{model}:generateContent", payload, {"x-goog-api-key": _key()}, timeout=timeout
        )
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError("Empty answer from the provider.")
        text, calls = "", []
        for i, part in enumerate((candidates[0].get("content") or {}).get("parts") or []):
            if "text" in part:
                text += part["text"]
            if "functionCall" in part:
                fc = part["functionCall"]
                calls.append(
                    ToolCall(id=f"gemini-{i}", name=fc.get("name", ""), arguments=fc.get("args") or {})
                )
        usage = data.get("usageMetadata") or {}
        return ChatResult(
            text=text,
            tool_calls=calls,
            input_tokens=int(usage.get("promptTokenCount") or 0),
            output_tokens=int(usage.get("candidatesTokenCount") or 0),
            model=model,
        )
