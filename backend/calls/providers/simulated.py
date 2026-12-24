"""The simulated provider. No call leaves this program: there is no line, no sound and no other person.

An invented caller is a few facts in `call.sim`: when they give up waiting, whether they take the offer of a
callback, and for calls we place, what happens and when. `due_events` turns these into the events a real
provider would send, so everything after that point is the same code."""

import random
import uuid
from datetime import datetime, timedelta

from .base import ANSWERED, FAILED, HUNG_UP, ProviderEvent, TelephonyProvider

DIAL_SECONDS = 4
# How often a dialled person picks up, in the simulation.
OUTCOMES = {"answered": 62, "no_answer": 20, "busy": 11, "switched_off": 7}


def new_ref() -> str:
    return f"sim-{uuid.uuid4().hex}"


class SimulatedProvider(TelephonyProvider):
    name = "simulated"
    simulated = True

    def place_call(self, call, at) -> None:
        result = call.sim.get("result")
        if result not in OUTCOMES:
            result = random.choices(list(OUTCOMES), weights=OUTCOMES.values())[0]  # noqa: S311 - a demo
        call.sim = {
            **call.sim,
            "result": result,
            "result_at": (at + timedelta(seconds=DIAL_SECONDS)).isoformat(),
        }

    def connect(self, call, user) -> None:
        # Somebody answered: the invented caller is patient from now on.
        call.sim = {k: v for k, v in call.sim.items() if k not in ("gives_up_at", "takes_callback")}

    def hang_up(self, call) -> None:
        pass

    def hold(self, call, on) -> None:
        pass

    def mute(self, call, on) -> None:
        pass

    def say(self, call, text) -> None:
        pass

    def due_events(self, call) -> list[ProviderEvent]:
        out = []
        if call.status == "dialing" and call.sim.get("result_at"):
            at, result = datetime.fromisoformat(call.sim["result_at"]), call.sim["result"]
            kind = ANSWERED if result == "answered" else FAILED
            out.append(ProviderEvent(kind, call.provider_ref, at, reason="" if kind == ANSWERED else result))
        # Whoever is talking stays until our side ends the call; whoever waits gives up at some point.
        if call.status in ("ivr", "queued", "ringing") and call.sim.get("gives_up_at"):
            at = datetime.fromisoformat(call.sim["gives_up_at"])
            out.append(ProviderEvent(HUNG_UP, call.provider_ref, at))
        return out
