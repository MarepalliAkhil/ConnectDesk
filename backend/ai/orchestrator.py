"""One turn of the AI assistant, with every guard in order.

    session user -> agent (by role) -> gate (switches, consent, caps, budget, breaker)
      -> refusal precheck -> model with ONLY the agent's permitted tools -> tool calls checked on the
      server (writes become proposal cards) -> output checks (secrets, instructions, numbers) -> answer
      -> encrypted memory, call log (hashes and counts only)

Any "no" from the gate, and any provider failure, answers in the rule-based basic mode instead, silently.
"""

import hashlib
import json
import time
from collections.abc import Iterator

from . import agents, control, safety, tools
from .basic import basic_reply
from .models import AICall, AIMemory, AIToolCall, Outcome
from .providers import Message, NotConfigured, ProviderError, chat_model, chat_provider
from .providers.base import split_for_stream

MAX_MESSAGE = 1000


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _memory(user):
    return AIMemory.objects.for_org(user.org).filter(user=user)


def load_memory(user, turns: int) -> list[dict]:
    row = _memory(user).first() if turns > 0 else None
    try:
        return json.loads(row.messages)[-turns * 2 :] if row else []
    except ValueError:
        return []


def save_memory(user, items: list[dict], turns: int) -> None:
    if turns > 0:
        AIMemory.objects.for_org(user.org).update_or_create(
            user=user, defaults={"messages": json.dumps(items[-turns * 2 :])}
        )


def clear_memory(user) -> int:
    return _memory(user).delete()[0]


def _log(user, agent, outcome, started, *, tools_used=(), tool_rows=(), tokens=(0, 0), model="", text=""):
    call = AICall.objects.for_org(user.org).create(
        user=user,
        role=user.role,
        agent=agent or "",
        provider=chat_provider().name if outcome not in (Outcome.OFF,) else "",
        model=model,
        tools=list(tools_used),
        outcome=outcome,
        latency_ms=int((time.monotonic() - started) * 1000),
        input_tokens=tokens[0],
        output_tokens=tokens[1],
        cost=control.estimate_cost(*tokens),
        input_hash=_hash(text),
    )
    for name, out, latency in tool_rows:
        AIToolCall.objects.create(call=call, tool=name[:60], outcome=out, latency_ms=latency)
    return call


def turn(user, message: str, request=None, documents=()) -> Iterator[dict]:
    """Events: meta, text (pieces), proposal, done; or basic (the rule-based reply) when the model is
    not used.

    `documents` are (source, text) pairs (an uploaded file, a pasted email). They are cleaned
    and wrapped as data, never as instructions, next to the person's message."""
    started = time.monotonic()
    message = safety.clean(message, limit=MAX_MESSAGE).strip()
    s = control.get_settings(user.org)
    agent = agents.route(user, message)
    reason = control.gate(user, agent, s)
    if reason is not None:
        if s.enabled and reason not in (Outcome.OFF,):
            _log(user, agent, reason, started, text=message)
        yield {"type": "basic", "reason": reason, "reply": basic_reply(message, user)}
        return

    refusal = safety.precheck(message)
    if refusal:
        _log(user, agent, Outcome.REFUSED, started, text=message)
        yield {"type": "meta", "agent": agent, "ai": True}
        yield from _emit(refusal)
        yield {
            "type": "done",
            "answer": refusal,
            "agent": agent,
            "outcome": Outcome.REFUSED,
            "ai_generated": False,
        }
        return

    ctx = tools.Ctx(user=user, request=request, message=message)
    offered = tools.tools_for(user, agent)
    offered_names = [t.name for t in offered]
    memory = load_memory(user, s.memory_turns)
    messages = [Message("system", agents.system_prompt(agent, user))]
    for item in memory:
        messages.append(Message(item["role"], item["content"]))
    parts = [safety.data_block("person's message", message)]
    parts += [safety.data_block(source, text) for source, text in documents]
    messages.append(Message("user", "\n\n".join(parts)))

    provider, model = chat_provider(), chat_model()
    tokens = [0, 0]
    tool_rows, tools_used, results, proposals = [], [], [], []
    answer, outcome = "", Outcome.OK
    yield {"type": "meta", "agent": agent, "ai": True}
    try:
        for _ in range(s.max_tool_calls + 1):
            result = _chat(provider, messages, offered, model, s)
            tokens[0] += result.input_tokens
            tokens[1] += result.output_tokens
            if not result.tool_calls:
                answer = result.text.strip()
                break
            if len(tools_used) >= s.max_tool_calls:
                answer = ""
                break
            messages.append(Message("assistant", result.text, tool_calls=result.tool_calls))
            for call in result.tool_calls[: max(0, s.max_tool_calls - len(tools_used))]:
                tools_used.append(call.name)
                out, payload = tools.run(ctx, call.name, call.arguments, offered_names)
                tool_rows.append((call.name, out, getattr(ctx, "last_latency", 0)))
                if "proposal" in payload:
                    proposals.append(payload["proposal"])
                    yield {"type": "proposal", "proposal": payload["proposal"]}
                text = json.dumps(payload, default=str)
                results.append(text)
                messages.append(
                    Message(
                        "tool",
                        safety.data_block(f"tool {call.name}", text),
                        tool_call_id=call.id,
                        name=call.name,
                    )
                )
    except (ProviderError, NotConfigured):
        control.record_failure(s)
        _log(
            user,
            agent,
            Outcome.ERROR,
            started,
            tools_used=tools_used,
            tool_rows=tool_rows,
            tokens=tuple(tokens),
            model=model,
            text=message,
        )
        yield {"type": "basic", "reason": Outcome.ERROR, "reply": basic_reply(message, user)}
        return
    control.record_success()

    summaries = [json.loads(r).get("summary") or json.loads(r).get("error") or "" for r in results]
    problem = safety.output_problem(answer, control.configured_secrets())
    if problem:
        answer, outcome = safety.REFUSAL_TEXT, Outcome.REFUSED
    elif not answer or not safety.numbers_ok(
        answer, [*results, *[m["content"] for m in memory if m["role"] == "assistant"]], [message]
    ):
        if answer or summaries:
            outcome = Outcome.TEMPLATE
        answer = (
            " ".join(s for s in summaries if s)
            or "I could not find that. Try the menu, or ask me another way."
        )
    answer = answer[:2000]

    save_memory(
        user,
        [
            *memory,
            {"role": "user", "content": safety.redact(message)},
            {"role": "assistant", "content": safety.redact(answer)},
        ],
        s.memory_turns,
    )
    _log(
        user,
        agent,
        outcome,
        started,
        tools_used=tools_used,
        tool_rows=tool_rows,
        tokens=tuple(tokens),
        model=model,
        text=message,
    )
    yield from _emit(answer)
    yield {
        "type": "done",
        "answer": answer,
        "agent": agent,
        "outcome": outcome,
        "ai_generated": outcome == Outcome.OK,
        "proposals": proposals,
    }


def _chat(provider, messages, offered, model, s):
    last = None
    for _attempt in range(s.retries + 1):
        try:
            return provider.chat(
                messages,
                [t.spec() for t in offered],
                model=model,
                max_tokens=s.max_output_tokens,
                timeout=s.timeout_seconds,
            )
        except NotConfigured:
            raise
        except ProviderError as exc:
            last = exc
    raise last or ProviderError("No answer.")


def _emit(text: str) -> Iterator[dict]:
    for piece in split_for_stream(text):
        yield {"type": "text", "delta": piece}


def run(user, message: str, request=None, documents=()) -> dict:
    """The whole turn as one JSON answer (used without streaming)."""
    out = {"mode": "ai", "answer": "", "proposals": []}
    for event in turn(user, message, request, documents):
        if event["type"] == "basic":
            return {"mode": "basic", "reason": event["reason"], "reply": event["reply"]}
        if event["type"] == "done":
            out.update({k: v for k, v in event.items() if k != "type"})
    return out
