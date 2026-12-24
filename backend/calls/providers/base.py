"""The adapter interface between ConnectDesk and whoever carries the calls.

The engine (calls/engine.py) decides: menus, queues, routing, states, records. A provider only carries out
(`place_call`, `connect`, `hang_up`, ...) and reports what happened as a `ProviderEvent`, which goes to
`engine.handle_event`. A real provider would call its HTTP API in these methods, and would have one signed
webhook endpoint that turns its messages into the same events."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

# What a provider may report
INCOMING = "incoming"  # somebody is calling: number
DIGIT = "digit"  # the caller pressed a key: digit
ANSWERED = "answered"  # the person we dialled picked up
FAILED = "failed"  # they did not: reason is no_answer, busy or switched_off
HUNG_UP = "hung_up"  # the other side ended the call


@dataclass(frozen=True)
class ProviderEvent:
    kind: str
    ref: str  # the provider's own id of the call
    at: datetime
    number: str = ""
    digit: str = ""
    reason: str = ""
    extra: dict = field(default_factory=dict)


class TelephonyProvider(ABC):
    name: str
    simulated: bool

    @abstractmethod
    def place_call(self, call, at: datetime) -> None:
        """Dial `call.number`. The answer comes later, as ANSWERED or FAILED."""

    @abstractmethod
    def connect(self, call, user) -> None:
        """Join the caller and this person's softphone."""

    @abstractmethod
    def hang_up(self, call) -> None: ...

    @abstractmethod
    def hold(self, call, on: bool) -> None: ...

    @abstractmethod
    def mute(self, call, on: bool) -> None: ...

    @abstractmethod
    def say(self, call, text: str) -> None:
        """Read a menu or a message to the caller."""

    @abstractmethod
    def due_events(self, call) -> list[ProviderEvent]:
        """Events a provider can foresee. Only a simulation can; a real provider returns none and reports
        through its webhook."""
