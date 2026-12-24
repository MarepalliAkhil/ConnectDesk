"""Anthropic Claude (Messages API) without an SDK. Key: ANTHROPIC_API_KEY; models: AI_CHAT_MODEL."""

import json

from django.conf import settings

from .base import ChatResult, Message, NotConfigured, Provider, ProviderError, StreamEvent, ToolCall, ToolSpec
from .http import post_json, post_sse

URL = "https://api.anthropic.com/v1/messages"
VERSION = "2023-06-01"


def _headers() -> dict:
    if not settings.ANTHROPIC_API_KEY:
        raise NotConfigured("Set ANTHROPIC_API_KEY in backend/.env.")
    return {"x-api-key": settings.ANTHROPIC_API_KEY, "anthropic-version": VERSION}


def _payload(messages: list[Message], tools: list[ToolSpec], model: str, max_tokens: int) -> dict:
    if not model:
        raise NotConfigured("Set AI_CHAT_MODEL (for example a fast Claude model) in backend/.env.")
    system = "\n\n".join(m.content for m in messages if m.role == "system")
    out: list[dict] = []
    for m in messages:
        if m.role == "system":
            continue
        if m.role == "tool":
            block = {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        elif m.role == "assistant" and m.tool_calls:
            blocks = [{"type": "text", "text": m.content}] if m.content else []
            blocks += [
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments} for c in m.tool_calls
            ]
            out.append({"role": "assistant", "content": blocks})
        else:
            out.append({"role": m.role, "content": m.content})
    payload = {"model": model, "max_tokens": max_tokens, "system": system, "messages": out}
    if tools:
        payload["tools"] = [
            {"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools
        ]
    return payload


class AnthropicProvider(Provider):
    name = "anthropic"

    def chat(self, messages, tools, *, model, max_tokens, timeout):
        data = post_json(URL, _payload(messages, tools, model, max_tokens), _headers(), timeout=timeout)
        text, calls = "", []
        for block in data.get("content") or []:
            if block.get("type") == "text":
                text += block.get("text", "")
            elif block.get("type") == "tool_use":
                calls.append(
                    ToolCall(
                        id=block.get("id", ""), name=block.get("name", ""), arguments=block.get("input") or {}
                    )
                )
        usage = data.get("usage") or {}
        if not text and not calls:
            raise ProviderError("Empty answer from the provider.")
        return ChatResult(
            text=text,
            tool_calls=calls,
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            model=data.get("model", model),
        )

    def stream(self, messages, tools, *, model, max_tokens, timeout):
        payload = {**_payload(messages, tools, model, max_tokens), "stream": True}
        text, calls, current, usage = "", [], None, {"input_tokens": 0, "output_tokens": 0}
        for event in post_sse(URL, payload, _headers(), timeout=timeout):
            kind = event.get("type")
            if kind == "message_start":
                usage["input_tokens"] = int(
                    ((event.get("message") or {}).get("usage") or {}).get("input_tokens") or 0
                )
            elif kind == "content_block_start":
                block = event.get("content_block") or {}
                if block.get("type") == "tool_use":
                    current = {"id": block.get("id", ""), "name": block.get("name", ""), "json": ""}
            elif kind == "content_block_delta":
                delta = event.get("delta") or {}
                if delta.get("type") == "text_delta":
                    text += delta.get("text", "")
                    yield StreamEvent("text", delta.get("text", ""))
                elif delta.get("type") == "input_json_delta" and current is not None:
                    current["json"] += delta.get("partial_json", "")
            elif kind == "content_block_stop" and current is not None:
                try:
                    args = json.loads(current["json"] or "{}")
                except ValueError:
                    args = {}
                calls.append(ToolCall(id=current["id"], name=current["name"], arguments=args))
                current = None
            elif kind == "message_delta":
                usage["output_tokens"] = int((event.get("usage") or {}).get("output_tokens") or 0)
        yield StreamEvent("done", result=ChatResult(text=text, tool_calls=calls, model=model, **usage))
