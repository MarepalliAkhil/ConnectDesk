"""The tool registry: the only things a model can ask for. Each tool has

- a JSON schema, checked on the server (unknown fields are refused);
- a shared/policy.json action, the same one the matching screen uses, checked again for every call;
- a kind: "read" tools return only what the person may see (their handler goes through the module's normal,
  organisation-scoped services); "write" tools never run: they create a proposal card that the person must
  Confirm, and then the module's normal service runs with its normal rules.

A module registers its tools in an `ai_tools.py` (see notes/ai_tools.py), loaded at start-up."""

import json
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from core.policy import can

from .providers import ToolSpec


class ToolDenied(Exception):
    """Permission or ownership refused. The message is safe to show."""


class ToolInvalid(Exception):
    """Arguments failed validation. The message is safe to show."""


@dataclass
class Ctx:
    user: object
    request: object = None
    message: str = ""  # the person's own words this turn: write tools need them to ask for the change
    last_latency: int = 0


@dataclass
class Tool:
    name: str
    description: str  # end with "Use for: word, word." (the fake provider reads these words)
    parameters: dict
    action: str
    agents: tuple
    kind: str = "read"  # "read" | "write"
    handler: Callable | None = None  # read: (ctx, args) -> {"summary": str, "data": ...}
    prepare: Callable | None = None  # write: (ctx, args) -> (summary for the card, args to store)
    execute: Callable | None = None  # write, after Confirm: (user, args, request) -> {"summary": str}
    # Write tools: the person's own message must ask for this kind of change, so instructions hidden in a
    # document or a tool result cannot even prepare a card.
    intent: str = ""

    def __post_init__(self):
        if self.kind == "write" and not (self.prepare and self.execute and self.intent):
            raise ValueError(f"{self.name}: a write tool needs prepare, execute and intent.")
        if self.kind == "read" and not self.handler:
            raise ValueError(f"{self.name}: a read tool needs a handler.")

    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, self.parameters)

    def allows(self, user) -> bool:
        return can(user, self.action)


TOOLS: dict[str, Tool] = {}


def register(tool: Tool) -> Tool:
    TOOLS[tool.name] = tool
    return tool


def obj(props: dict, required=()) -> dict:
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


def validate(schema: dict, args) -> dict:
    """A small JSON-schema check: object, string (maxLength, enum, date, uuid), integer, boolean."""
    if not isinstance(args, dict):
        raise ToolInvalid("Arguments must be an object.")
    props = schema.get("properties", {})
    unknown = set(args) - set(props)
    if unknown:
        raise ToolInvalid(f"Unknown field: {sorted(unknown)[0]}.")
    for name in schema.get("required", []):
        if args.get(name) in (None, ""):
            raise ToolInvalid(f"{name} is required.")
    out = {}
    for name, rule in props.items():
        value = args.get(name)
        if value is None:
            continue
        kind = rule.get("type")
        if kind == "string":
            if not isinstance(value, str):
                raise ToolInvalid(f"{name} must be text.")
            value = value.strip()
            if len(value) > rule.get("maxLength", 200):
                raise ToolInvalid(f"{name} is too long.")
            if "enum" in rule and value not in rule["enum"]:
                raise ToolInvalid(f"{name} must be one of: {', '.join(rule['enum'])}.")
            try:
                if rule.get("format") == "date":
                    date.fromisoformat(value)
                elif rule.get("format") == "uuid":
                    uuid.UUID(value)
            except ValueError:
                raise ToolInvalid(f"{name} is not a valid {rule['format']}.") from None
        elif kind == "integer":
            if not isinstance(value, int) or isinstance(value, bool):
                raise ToolInvalid(f"{name} must be a whole number.")
            if not rule.get("minimum", -(10**9)) <= value <= rule.get("maximum", 10**9):
                raise ToolInvalid(f"{name} is out of range.")
        elif kind == "boolean" and not isinstance(value, bool):
            raise ToolInvalid(f"{name} must be true or false.")
        out[name] = value
    return out


def tools_for(user, agent: str) -> list[Tool]:
    """The tools the model is offered: the agent's tools that the person's role may use."""
    return [t for t in TOOLS.values() if agent in t.agents and t.allows(user)]


def run(ctx: Ctx, name: str, args, offered: list[str]) -> tuple[str, dict]:
    """Run one tool call. Returns (outcome, payload). Never raises for the model's mistakes."""
    from .models import ToolOutcome as O

    started = time.monotonic()
    tool = TOOLS.get(name)
    try:
        if tool is None or name not in offered:
            return O.NOT_OFFERED, {"error": "That tool is not available to you."}
        if not tool.allows(ctx.user):
            return O.DENIED, {"error": "Your role may not do that."}
        if tool.kind == "write" and not re.search(tool.intent, ctx.message or "", re.I):
            return O.DENIED, {"error": "You did not ask for that change, so I did not prepare it."}
        clean_args = validate(tool.parameters, args)
        with transaction.atomic():
            if tool.kind == "write":
                summary, stored = tool.prepare(ctx, clean_args)
                proposal = create_proposal(ctx.user, tool.name, stored, summary)
                return O.PROPOSAL, {
                    "summary": f"I prepared this for you to confirm: {summary}",
                    "proposal": proposal_dict(proposal),
                }
            return O.OK, tool.handler(ctx, clean_args)
    except ToolDenied as exc:
        return O.DENIED, {"error": str(exc)}
    except ToolInvalid as exc:
        return O.INVALID, {"error": str(exc)}
    except Exception:  # a broken tool must never break the turn
        import logging

        logging.getLogger(__name__).exception("Tool %s failed", name)
        return O.ERROR, {"error": "That did not work. Please use the normal page for it."}
    finally:
        ctx.last_latency = int((time.monotonic() - started) * 1000)


# ---------------------------------------------------------------- proposals
PROPOSAL_MINUTES = 30


def create_proposal(user, tool: str, args: dict, summary: str):
    from .models import AIProposal

    return AIProposal.objects.for_org(user.org).create(
        user=user,
        tool=tool,
        args=json.dumps(args),
        summary=summary,
        expires_at=timezone.now() + timedelta(minutes=PROPOSAL_MINUTES),
    )


def proposal_dict(p) -> dict:
    return {
        "id": str(p.id),
        "tool": p.tool,
        "summary": p.summary,
        "status": p.status,
        "expires_at": p.expires_at.isoformat(),
        "result": p.result,
    }


def _own_pending(user, proposal_id):
    """The person's own card in this organisation, locked so a double click cannot run it twice."""
    from .models import AIProposal

    rows = AIProposal.objects.for_org(user.org).select_for_update(of=("self",))
    return rows.filter(pk=proposal_id, user=user).first()


def confirm(user, proposal_id, request=None) -> dict | None:
    """The person pressed Confirm. Permissions are checked again now, by the policy and by the service."""
    from rest_framework.exceptions import APIException, ValidationError

    from core.audit import audit

    from .models import ProposalStatus as P

    with transaction.atomic():
        proposal = _own_pending(user, proposal_id)
        if proposal is None:
            return None
        if proposal.status != P.PENDING:
            raise ValidationError({"detail": "This card was already used."})
        tool = TOOLS.get(proposal.tool)
        if proposal.expires_at <= timezone.now():
            proposal.status, proposal.result = P.EXPIRED, {"summary": "This card expired. Ask again."}
        elif tool is None or not tool.allows(user):
            proposal.status, proposal.result = P.FAILED, {"summary": "Your role may not do that."}
        else:
            try:
                with transaction.atomic():
                    proposal.result = tool.execute(user, json.loads(proposal.args), request)
                proposal.status = P.DONE
            except (ToolDenied, APIException) as exc:
                proposal.status, proposal.result = P.FAILED, {"summary": _detail(exc)}
        proposal.decided_at = timezone.now()
        proposal.save(update_fields=["status", "result", "decided_at"])
        done = proposal.status
        audit(request, "ai.proposal_confirmed", actor=user, target=proposal, tool=proposal.tool, status=done)
    return proposal_dict(proposal)


def cancel(user, proposal_id, request=None) -> dict | None:
    from core.audit import audit

    from .models import ProposalStatus as P

    with transaction.atomic():
        proposal = _own_pending(user, proposal_id)
        if proposal is None:
            return None
        if proposal.status == P.PENDING:
            proposal.status, proposal.decided_at = P.CANCELLED, timezone.now()
            proposal.save(update_fields=["status", "decided_at"])
            audit(request, "ai.proposal_cancelled", actor=user, target=proposal, tool=proposal.tool)
    return proposal_dict(proposal)


def _detail(exc) -> str:
    detail = getattr(exc, "detail", str(exc))
    if isinstance(detail, dict):
        return " ".join(str(v[0] if isinstance(v, list) else v) for v in detail.values())[:300]
    if isinstance(detail, list):
        return " ".join(str(v) for v in detail)[:300]
    return str(detail)[:300]
