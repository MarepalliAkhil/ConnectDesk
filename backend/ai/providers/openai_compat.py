"""Any OpenAI-compatible endpoint (chat completions). OPENAI_COMPAT_BASE_URL and
OPENAI_COMPAT_API_KEY."""

import json

from django.conf import settings

from .base import ChatResult, Message, NotConfigured, Provider, ProviderError, ToolCall, ToolSpec
from .http import post_json


def _base_and_headers() -> tuple[str, dict]:
    if not settings.OPENAI_COMPAT_BASE_URL or not settings.OPENAI_COMPAT_API_KEY:
        raise NotConfigured("Set OPENAI_COMPAT_BASE_URL and OPENAI_COMPAT_API_KEY in backend/.env.")
    if not settings.OPENAI_COMPAT_BASE_URL.startswith("https://"):
        raise NotConfigured("OPENAI_COMPAT_BASE_URL must start with https://.")
    return settings.OPENAI_COMPAT_BASE_URL, {"Authorization": f"Bearer {settings.OPENAI_COMPAT_API_KEY}"}


def _messages(messages: list[Message]) -> list[dict]:
    out = []
    for m in messages:
        if m.role == "tool":
            out.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content})
        elif m.role == "assistant" and m.tool_calls:
            out.append(
                {
                    "role": "assistant",
                    "content": m.content or None,
                    "tool_calls": [
                        {
                            "id": c.id,
                            "type": "function",
                            "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
                        }
                        for c in m.tool_calls
                    ],
                }
            )
        else:
            out.append({"role": m.role, "content": m.content})
    return out


class OpenAICompatibleProvider(Provider):
    name = "openai-compatible"

    def chat(self, messages, tools: list[ToolSpec], *, model, max_tokens, timeout):
        if not model:
            raise NotConfigured("Set AI_CHAT_MODEL in backend/.env.")
        base, headers = _base_and_headers()
        payload = {"model": model, "messages": _messages(messages), "max_tokens": max_tokens}
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
                }
                for t in tools
            ]
        data = post_json(f"{base}/chat/completions", payload, headers, timeout=timeout)
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError("Empty answer from the provider.")
        message = choices[0].get("message") or {}
        calls = []
        for c in message.get("tool_calls") or []:
            fn = c.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                args = {}
            calls.append(ToolCall(id=c.get("id", ""), name=fn.get("name", ""), arguments=args))
        usage = data.get("usage") or {}
        return ChatResult(
            text=message.get("content") or "",
            tool_calls=calls,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            model=data.get("model", model),
        )
