"""The call centre: menus, queues, routing, agent states and transfers.

Everything that changes a call goes through one `Engine`, opened with `with engine.open_engine(org) as e:`.
Opening it locks the organisation's call settings, so two requests can never give one call to two people or
two calls to one person. It then catches up with the clock (`advance`): there is no background process, so
whatever was due since the last look (a caller who gave up, a wrap-up that ended, a queue that overflowed)
is applied now, in order and at the time it was due. The softphone and the wallboard look every few seconds
and the tick every 15 minutes, and the records come out the same either way.

The engine never knows who carries the calls: see providers/base.py."""

import logging
from contextlib import contextmanager
from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from contacts.models import Contact, phone_index, phone_key
from core.audit import audit
from notifications.services import group_name, push_group
from teams import services as teams
from teams.calendar import calendar_for
from teams.models import Availability, TeamMember

from . import ivr, transcripts
from .models import (
    LIVE,
    WITH_AGENT,
    AfterHours,
    AgentState,
    AgentStateLog,
    Call,
    Callback,
    CallbackReason,
    CallQueue,
    CallSettings,
    CallStatus,
    Direction,
    DoNotCall,
    Result,
    State,
)
from .providers import get_provider
from .providers.base import ANSWERED, DIGIT, FAILED, HUNG_UP, INCOMING, ProviderEvent
from .providers.simulated import new_ref

log = logging.getLogger(__name__)

IVR_TIMEOUT = timedelta(seconds=30)  # no key pressed: the default team takes the call
STALE = timedelta(minutes=5)  # the person's page is closed: offline
LOST = timedelta(minutes=10)  # closed in the middle of a call: the call ends
MAX_STEPS = 500
CHOSEN = (State.AVAILABLE, State.BREAK, State.OFFLINE)  # what a person may choose; the rest follows the calls


def refuse(message: str):
    raise ValidationError({"detail": message})


# ---------------------------------------------------------------- settings
def call_settings(org) -> CallSettings:
    """The organisation's settings; the first call sets up the menu, and a queue for every team."""
    row = CallSettings.objects.for_org(org).first()
    if row is None:
        rows = teams.teams(org)
        with transaction.atomic():
            row, _ = CallSettings.objects.for_org(org).get_or_create(
                org=org, defaults={"ivr": ivr.default_tree(rows)}
            )
    return row


def queue_of(team) -> CallQueue:
    return CallQueue.objects.for_org(team.org).get_or_create(team=team)[0]


def queues(org) -> dict:
    """{team id: queue}, with a queue for every team."""
    found = {q.team_id: q for q in CallQueue.objects.for_org(org).select_related("team", "overflow_team")}
    for team in teams.teams(org):
        if team.pk not in found:
            found[team.pk] = queue_of(team)
    return found


def is_do_not_call(org, number: str) -> bool:
    return DoNotCall.objects.for_org(org).filter(number_bidx=phone_index(number)).exists()


def find_contact(org, number: str) -> Contact | None:
    index = phone_index(number)
    if not index:
        return None
    return Contact.objects.for_org(org).filter(phone_bidx=index).order_by("created_at").first()


# ---------------------------------------------------------------- opening
@contextmanager
def open_engine(org, now: datetime | None = None):
    with transaction.atomic():
        call_settings(org)
        settings = CallSettings.objects.for_org(org).select_for_update().get()
        engine = Engine(org, settings, now or timezone.now())
        engine.advance()
        yield engine
        engine.route(engine.now)
        engine.announce()


def something_is_live(org) -> bool:
    """A cheap look before locking: is there a call, or anybody who is not offline?"""
    return (
        Call.objects.for_org(org).filter(status__in=LIVE).exists()
        or AgentState.objects.for_org(org).exclude(state=State.OFFLINE).exists()
    )


def catch_up(org, now: datetime | None = None) -> None:
    if something_is_live(org):
        with open_engine(org, now):
            pass


class Engine:
    def __init__(self, org, settings: CallSettings, now: datetime):
        self.org, self.settings, self.now = org, settings, now
        self.provider = get_provider()
        self.changed = False
        self.rings: list[tuple] = []
        self._calendar = None
        self._queues = None

    # -------------------------------------------------------- small helpers
    @property
    def calls(self):
        # Two links to a person each, which may be empty: joined, not locked (the settings row is the lock).
        return Call.objects.for_org(self.org).select_related("contact__company", "team", "agent", "consult")

    @property
    def calendar(self):
        self._calendar = self._calendar or calendar_for(self.org)
        return self._calendar

    @property
    def queues(self) -> dict:
        self._queues = self._queues or queues(self.org)
        return self._queues

    def default_team(self):
        return teams.desk_settings(self.org).default_team or teams.teams(self.org).first()

    def save(self, call: Call) -> None:
        call.save()
        self.changed = True

    def announce(self) -> None:
        """After the commit: every open page of the organisation looks again, and phones ring."""
        if not self.changed:
            return
        users = list(teams.workers(self.org).values_list("user", flat=True))
        rings, org_id = self.rings, self.org.pk

        def send():
            for user_id, payload in rings:
                push_group(group_name(user_id, org_id), payload)
            for user_id in users:
                push_group(group_name(user_id, org_id), {"kind": "calls_changed"})

        transaction.on_commit(send)

    # -------------------------------------------------------- states
    def state_of(self, user) -> AgentState:
        return AgentState.objects.for_org(self.org).get_or_create(
            user=user, defaults={"since": self.now, "resume": State.AVAILABLE}
        )[0]

    def set_state(self, user, state: str, at: datetime, *, why: str = "", resume: str = "") -> AgentState:
        """Change a state, close its line in the log and audit how long it lasted."""
        row = self.state_of(user)
        before, seconds = row.state, max(0, int((at - row.since).total_seconds()))
        if resume:
            row.resume = resume
        if before != state:
            row.state, row.since = state, at
            logs = AgentStateLog.objects.for_org(self.org).filter(user=user)
            logs.filter(ended_at=None).update(ended_at=at)
            logs.create(user=user, state=state, started_at=at)
            audit(
                None,
                "calls.state_changed",
                actor=user,
                target=row,
                **{"from": before, "to": state, "seconds": seconds, "why": why or "chosen"},
            )
            self.changed = True
        row.wrap_until = (
            at + timedelta(seconds=self.settings.wrap_up_seconds) if state == State.WRAP_UP else None
        )
        row.save()
        return row

    def choose_state(self, user, state: str) -> AgentState:
        """The switcher in the header. During a call it decides what comes after the wrap-up."""
        if state not in CHOSEN:
            refuse("Choose available, on a break or offline.")
        # The same choice counts for tickets that are assigned in turn.
        teams.set_away(user, state != State.AVAILABLE)
        row = self.state_of(user)
        if self.live_call(user):
            row.resume = state
            row.save(update_fields=["resume"])
            self.changed = True
            return row
        return self.set_state(user, state, self.now, resume=state)

    def live_call(self, user) -> Call | None:
        mine = Q(agent=user, status__in=WITH_AGENT) | Q(consult=user, status=CallStatus.ACTIVE)
        return self.calls.filter(mine).first()

    def _busy(self) -> set:
        """Everybody whose phone rings or who talks."""
        busy = set()
        for agent, consult in (
            Call.objects.for_org(self.org).filter(status__in=WITH_AGENT).values_list("agent", "consult")
        ):
            busy |= {agent, consult}
        return busy

    # -------------------------------------------------------- the clock
    def advance(self) -> None:
        """Apply everything that was due before now, the earliest first."""
        for _ in range(MAX_STEPS):
            due = [step for step in self._schedule() if step[0] <= self.now]
            if not due:
                return
            at, _, act = min(due, key=lambda step: step[:2])
            act(at)
            self.route(at)
        log.error("The call centre of %s is still behind after %s steps", self.org.pk, MAX_STEPS)

    def _schedule(self):
        """(when, order, what to do) for every live call and everybody who is not offline."""
        n = 0
        for call in self.calls.filter(status__in=LIVE):
            for event in self.provider.due_events(call):
                n += 1
                yield event.at, n, lambda at, e=event: self.handle_event(e)
            n += 1
            if call.status == CallStatus.IVR and call.ivr_since:
                yield (
                    call.ivr_since + IVR_TIMEOUT,
                    n,
                    lambda at, c=call: self._enqueue(c, self.default_team(), at),
                )
            elif call.status == CallStatus.QUEUED:
                queue = self.queues[call.team_id]
                wait = queue.callback_after_seconds
                if wait and call.sim.get("takes_callback"):
                    yield (
                        call.queued_at + timedelta(seconds=wait),
                        n,
                        lambda at, c=call: self.want_callback(c, at),
                    )
                n += 1
                yield (
                    call.queued_at + timedelta(seconds=queue.max_wait_seconds),
                    n,
                    lambda at, c=call: self._waited_too_long(c, at),
                )
            elif call.status == CallStatus.RINGING:
                limit = call.ring_started_at + timedelta(seconds=self.settings.ring_seconds)
                yield limit, n, lambda at, c=call: self._nobody_picked_up(c, at)
            elif call.status == CallStatus.ACTIVE and call.consult_id and not call.consult_joined:
                limit = call.consult_since + timedelta(seconds=self.settings.ring_seconds)
                yield limit, n, lambda at, c=call: self._consult_over(c, at, "did not answer")
        seen = dict(Availability.objects.for_org(self.org).values_list("user", "last_seen_at"))
        rows = AgentState.objects.for_org(self.org).exclude(state=State.OFFLINE).select_related("user")
        for row in rows:
            n += 1
            last = max(filter(None, (seen.get(row.user_id), row.since)))
            if row.state == State.WRAP_UP:
                yield row.wrap_until, n, lambda at, r=row: self._wrap_up_over(r.user, at)
            elif row.state == State.ON_CALL:
                yield last + LOST, n, lambda at, r=row: self._page_lost(r.user, at)
            else:
                yield (
                    last + STALE,
                    n,
                    lambda at, r=row: self.set_state(r.user, State.OFFLINE, at, why="page closed"),
                )

    def finish_wrap_up(self, user) -> None:
        """The person is done sooner than the timer."""
        self._wrap_up_over(user, self.now)

    def _wrap_up_over(self, user, at) -> None:
        self.set_state(user, self.state_of(user).resume, at, why="wrap-up over")

    def _page_lost(self, user, at) -> None:
        call = self.live_call(user)
        if call and call.agent_id == user.pk:
            self._end(call, at, Result.ANSWERED if call.answered_at else Result.CANCELLED)
        elif call:
            self._consult_over(call, at, "left")
        self.set_state(user, State.OFFLINE, at, why="page closed")

    # -------------------------------------------------------- events of the provider
    def handle_event(self, event: ProviderEvent) -> Call | None:
        """The one door for what happens on the line, whichever provider reports it."""
        if event.kind == INCOMING:
            return self._incoming(event)
        call = self.calls.filter(provider_ref=event.ref).exclude(status=CallStatus.ENDED).first()
        if call is None:
            return None  # late news about a call that is over
        if event.kind == DIGIT:
            self._pressed(call, event.digit, event.at)
        elif event.kind == ANSWERED and call.status == CallStatus.DIALING:
            call.status, call.answered_at = CallStatus.ACTIVE, event.at
            self.save(call)
        elif event.kind == FAILED and call.status == CallStatus.DIALING:
            reason = event.reason if event.reason in Result.values else Result.NO_ANSWER
            self._end(call, event.at, reason)
        elif event.kind == HUNG_UP:
            self._end(call, event.at, Result.ANSWERED if call.answered_at else Result.ABANDONED)
        return call

    def _incoming(self, event: ProviderEvent) -> Call:
        contact = find_contact(self.org, event.number)
        call = Call(
            org=self.org,
            provider=self.provider.name,
            provider_ref=event.ref,
            direction=Direction.INCOMING,
            status=CallStatus.IVR,
            number=event.number,
            contact=contact,
            created_at=event.at,
            sim=event.extra.get("sim", {}),
        )
        if not event.extra.get("ignore_hours") and not self.calendar.is_open(event.at):
            call.team = self.default_team()
            self.save(call)
            after = self.settings.after_hours
            kind = Result.VOICEMAIL if after == AfterHours.VOICEMAIL else Result.CALLBACK
            self.provider.say(call, "We are closed now.")
            self._owe_callback(call, CallbackReason.AFTER_HOURS, event.at, voicemail=kind == Result.VOICEMAIL)
            self._end(call, event.at, kind)
            return call
        self._open_menu(call, self.settings.ivr.get("start", ""), event.at)
        return call

    # -------------------------------------------------------- the menu
    def _open_menu(self, call: Call, menu: str, at) -> None:
        tree = self.settings.ivr
        if menu not in tree.get("menus", {}):  # no menu set up: straight to the default team
            self._enqueue(call, self.default_team(), at)
            return
        call.status, call.ivr_menu, call.ivr_since = CallStatus.IVR, menu, at
        self.save(call)
        self.provider.say(call, tree["menus"][menu]["prompt"])

    def _pressed(self, call: Call, digit: str, at) -> None:
        if call.status == CallStatus.QUEUED and digit == "*":
            self.want_callback(call, at)
            return
        if call.status != CallStatus.IVR:
            return
        option = ivr.option_for(self.settings.ivr, call.ivr_menu, digit)
        if option is None:
            return  # an unknown key: the menu waits, and gives up after IVR_TIMEOUT
        call.ivr_path = [*call.ivr_path, {"digit": digit, "label": option["label"]}]
        team = teams.teams(self.org).filter(pk=option.get("team") or None).first() or self.default_team()
        if option["action"] == "menu":
            self._open_menu(call, option["menu"], at)
        elif option["action"] == "message":
            self.provider.say(call, option["text"])
            self._end(call, at, Result.MESSAGE)
        elif option["action"] == "voicemail":
            call.team = team
            self._owe_callback(call, CallbackReason.VOICEMAIL, at, voicemail=True)
            self._end(call, at, Result.VOICEMAIL)
        else:
            self._enqueue(call, team, at)

    # -------------------------------------------------------- queues
    def _enqueue(self, call: Call, team, at, *, front: bool = False) -> None:
        call.status, call.team, call.agent = CallStatus.QUEUED, team, None
        call.ring_started_at = None
        call.entered_at = call.entered_at or at
        # Back in front after a refusal: the wait goes on. A transferred caller starts a new wait.
        if not (front and call.queued_at and call.answered_at is None):
            call.queued_at = at
        self.save(call)

    def _waited_too_long(self, call: Call, at) -> None:
        other = self.queues[call.team_id].overflow_team
        if other and not call.overflowed:
            call.overflowed = True
            call.declined_by = []
            self._enqueue(call, other, at)
            return
        self._owe_callback(call, CallbackReason.MISSED, at)
        self._end(call, at, Result.MISSED)

    def want_callback(self, call: Call, at) -> None:
        """The caller takes the offer instead of waiting on. Offered only after the queue's time."""
        queue = self.queues.get(call.team_id)
        wait = queue.callback_after_seconds if queue else 0
        if call.status != CallStatus.QUEUED or not wait:
            refuse("This queue does not offer a callback.")
        if at < call.queued_at + timedelta(seconds=wait):
            refuse(f"The callback is offered after {wait} seconds of waiting.")
        self._owe_callback(call, CallbackReason.REQUESTED, at)
        self._end(call, at, Result.CALLBACK)

    def route(self, at) -> None:
        """Give waiting calls to people. Queues with a higher priority first, then who waits longest; the
        person of the team who has been available longest gets the call."""
        waiting = [c for c in self.calls.filter(status=CallStatus.QUEUED) if c.queued_at <= at]
        if not waiting:
            return
        waiting.sort(key=lambda c: (self.queues[c.team_id].priority, c.entered_at))
        busy = self._busy()
        workers = set(teams.workers(self.org).values_list("user", flat=True))
        free = [
            row
            for row in AgentState.objects.for_org(self.org)
            .filter(state=State.AVAILABLE)
            .select_related("user")
            .order_by("since")
            if row.user_id not in busy and row.user_id in workers
        ]
        members: dict = {}
        for team_id, user_id in TeamMember.objects.for_org(self.org).values_list("team", "user"):
            members.setdefault(team_id, set()).add(user_id)
        for call in waiting:
            team = members.get(call.team_id, set())
            pick = next(
                (r for r in free if r.user_id in team and str(r.user_id) not in call.declined_by), None
            )
            if pick:
                free.remove(pick)
                self._ring(call, pick.user, at)

    def _ring(self, call: Call, user, at) -> None:
        call.status, call.agent, call.ring_started_at = CallStatus.RINGING, user, at
        self.save(call)
        self.rings.append((user.pk, {"kind": "call_ringing", "call": str(call.pk)}))

    def _nobody_picked_up(self, call: Call, at) -> None:
        """The phone rang out: that person goes on a break, or the call would come back to an empty chair."""
        self.set_state(call.agent, State.BREAK, at, why="did not answer", resume=State.BREAK)
        self._enqueue(call, call.team, at, front=True)

    # -------------------------------------------------------- the person with the call
    def _mine(self, user, call_id, *statuses) -> Call:
        call = self.calls.filter(pk=call_id, agent=user).first()
        if call is None or call.status not in statuses:
            refuse("This call is no longer with you.")
        return call

    def accept(self, user, call_id) -> Call:
        call = self.calls.filter(pk=call_id).first()
        if (
            call
            and call.consult_id == user.pk
            and call.status == CallStatus.ACTIVE
            and not call.consult_joined
        ):
            call.consult_joined = True
            self.save(call)
            self.set_state(user, State.ON_CALL, self.now, why="call", resume=self.state_of(user).state)
            return call
        call = self._mine(user, call_id, CallStatus.RINGING)
        call.status = CallStatus.ACTIVE
        # A transferred call keeps the moment it was first answered.
        call.answered_at = call.answered_at or self.now
        self.provider.connect(call, user)
        self.save(call)
        self.set_state(user, State.ON_CALL, self.now, why="call", resume=self.state_of(user).state)
        self._close_callbacks(call, user)
        return call

    def decline(self, user, call_id) -> Call:
        call = self.calls.filter(
            pk=call_id, consult=user, consult_joined=False, status=CallStatus.ACTIVE
        ).first()
        if call:
            self._consult_over(call, self.now, "declined")
            return call
        call = self._mine(user, call_id, CallStatus.RINGING)
        call.declined_by = [*call.declined_by, str(user.pk)]
        self._enqueue(call, call.team, self.now, front=True)
        audit(None, "calls.declined", actor=user, target=call)
        return call

    def mute(self, user, call_id, on: bool) -> Call:
        call = self._mine(user, call_id, CallStatus.ACTIVE)
        call.muted = on
        self.provider.mute(call, on)
        self.save(call)
        return call

    def hold(self, user, call_id, on: bool) -> Call:
        call = self._mine(user, call_id, CallStatus.ACTIVE)
        if not on and call.consult_id:
            refuse("The caller waits while you talk to your colleague. Finish or cancel the transfer first.")
        self._hold(call, on, self.now)
        self.save(call)
        return call

    def _hold(self, call: Call, on: bool, at) -> None:
        if on and call.held_since is None:
            call.held_since = at
            self.provider.hold(call, True)
        elif not on and call.held_since:
            call.hold_seconds += int((at - call.held_since).total_seconds())
            call.held_since = None
            self.provider.hold(call, False)

    def end(self, user, call_id) -> Call:
        call = self.calls.filter(
            pk=call_id, consult=user, consult_joined=True, status=CallStatus.ACTIVE
        ).first()
        if call:  # the colleague of a warm transfer leaves
            self._consult_over(call, self.now, "left")
            return call
        call = self._mine(user, call_id, CallStatus.DIALING, CallStatus.ACTIVE)
        self.provider.hang_up(call)
        self._end(call, self.now, Result.ANSWERED if call.answered_at else Result.CANCELLED)
        return call

    # -------------------------------------------------------- transfers
    def transfer(self, user, call_id, *, kind: str, agent=None, team=None) -> Call:
        """Cold: the call leaves at once. Warm: a colleague is asked first, the caller waits on hold."""
        call = self._mine(user, call_id, CallStatus.ACTIVE)
        if call.consult_id:
            refuse("A transfer is already going on.")
        if agent is not None:
            if agent.pk == user.pk:
                refuse("Choose somebody else.")
            if self.state_of(agent).state != State.AVAILABLE or agent.pk in self._busy():
                refuse(f"{agent.full_name} is not available now.")
        entry = {
            "kind": kind,
            "from": user.full_name,
            "to": agent.full_name if agent else team.name,
            "at": self.now.isoformat(),
        }
        if kind == "warm":
            agent = agent or self._free_member(team, user)
            call.consult, call.consult_since, call.consult_joined = agent, self.now, False
            self._hold(call, True, self.now)
            call.transfers = [*call.transfers, {**entry, "to": agent.full_name, "done": False}]
            self.save(call)
            self.rings.append((agent.pk, {"kind": "call_ringing", "call": str(call.pk)}))
        else:
            self._hold(call, False, self.now)
            call.muted = False
            call.transfers = [*call.transfers, {**entry, "done": True}]
            call.declined_by = [str(user.pk)]
            if agent:
                self._ring(call, agent, self.now)
            else:
                call.overflowed = False
                self._enqueue(call, team, self.now)
            self.set_state(user, State.WRAP_UP, self.now, why="transferred")
        audit(None, "calls.transferred", actor=user, target=call, how=kind)
        return call

    def _free_member(self, team, user):
        members = TeamMember.objects.for_org(self.org).filter(team=team).values("user")
        rows = AgentState.objects.for_org(self.org).filter(state=State.AVAILABLE, user__in=members)
        busy = self._busy() | {user.pk}
        pick = next(
            (r.user for r in rows.select_related("user").order_by("since") if r.user_id not in busy), None
        )
        if pick is None:
            refuse(
                f"Nobody in {team.name} is available now. Transfer without asking and the caller waits there."
            )
        return pick

    def finish_transfer(self, user, call_id) -> Call:
        call = self._mine(user, call_id, CallStatus.ACTIVE)
        if not call.consult_joined:
            refuse("Your colleague has not answered yet.")
        call.agent, call.consult, call.consult_joined, call.consult_since = call.consult, None, False, None
        call.transfers = [*call.transfers[:-1], {**call.transfers[-1], "done": True}]
        call.muted = False
        self._hold(call, False, self.now)
        self.save(call)
        self.set_state(user, State.WRAP_UP, self.now, why="transferred")
        return call

    def cancel_transfer(self, user, call_id) -> Call:
        call = self._mine(user, call_id, CallStatus.ACTIVE)
        if not call.consult_id:
            refuse("There is no transfer to cancel.")
        self._consult_over(call, self.now, "cancelled")
        return call

    def _consult_over(self, call: Call, at, how: str) -> None:
        """No transfer after all: the caller is back with the person who had them."""
        colleague, joined = call.consult, call.consult_joined
        call.consult, call.consult_joined, call.consult_since = None, False, None
        call.transfers = [*call.transfers[:-1], {**call.transfers[-1], "done": False, "how": how}]
        self._hold(call, False, at)
        self.save(call)
        if joined:
            self.set_state(colleague, self.state_of(colleague).resume, at, why="transfer over")

    # -------------------------------------------------------- calling out
    def dial(
        self, user, number: str, *, contact=None, name: str = "", team=None, sim: dict | None = None
    ) -> Call:
        row = self.state_of(user)
        if self.live_call(user):
            refuse("You are already on a call.")
        if row.state == State.WRAP_UP:
            refuse("Finish the wrap-up of your last call first.")
        if len(phone_key(number)) < 7:
            refuse("Enter a complete phone number.")
        if is_do_not_call(self.org, number):
            audit(None, "calls.blocked", actor=user, org=self.org, reason="do_not_call")
            refuse("This number is on the do-not-call list.")
        team = team or teams.teams(self.org).filter(members__user=user).first() or self.default_team()
        call = Call(
            org=self.org,
            provider=self.provider.name,
            provider_ref=new_ref(),
            direction=Direction.OUTGOING,
            status=CallStatus.DIALING,
            number=number,
            caller_name=name,
            contact=contact or find_contact(self.org, number),
            team=team,
            agent=user,
            created_at=self.now,
            sim=sim or {},
        )
        self.provider.place_call(call, self.now)
        self.save(call)
        self.set_state(user, State.ON_CALL, self.now, why="call", resume=row.state)
        audit(None, "calls.dialled", actor=user, target=call)
        return call

    # -------------------------------------------------------- the end
    def _end(self, call: Call, at, result: str) -> None:
        had_agent = call.status in (CallStatus.DIALING, CallStatus.ACTIVE)
        agent, colleague = call.agent, call.consult if call.consult_joined else None
        self._hold(call, False, at)
        call.status, call.result, call.ended_at = CallStatus.ENDED, result, at
        call.consult, call.consult_joined, call.muted = None, False, False
        if call.answered_at:
            call.talk_seconds = max(0, int((at - call.answered_at).total_seconds()))
            call.transcript = transcripts.sample(
                call.team.name if call.team else "", call.talk_seconds, call.pk
            )
        elif not had_agent:
            call.agent = None  # it only rang there
        if result == Result.ABANDONED:
            # They gave up. Somebody who heard only the menu may not have wanted a person.
            if call.entered_at:
                self._owe_callback(call, CallbackReason.ABANDONED, at)
        self.save(call)
        from .records import write_log

        write_log(call)
        if had_agent and agent:
            self.set_state(agent, State.WRAP_UP, at, why="call ended")
        if colleague:
            self.set_state(colleague, self.state_of(colleague).resume, at, why="call ended")

    def _owe_callback(self, call: Call, reason: str, at, *, voicemail: bool = False) -> None:
        """Put the caller on the callback list, once per team however often they try."""
        if not phone_key(call.number):
            return
        if call._state.adding:
            call.save()
        team = call.team or self.default_team()
        open_ones = Callback.objects.for_org(self.org).filter(status="open", team=team)
        row = open_ones.filter(number_bidx=phone_index(call.number)).first()
        note = "Sample voicemail: “Please call me back when you can.”" if voicemail else ""
        if row:
            row.times += 1
            row.note = note or row.note
            row.save()
        else:
            seconds = self.settings.callback_minutes * 60
            Callback.objects.for_org(self.org).create(
                call=call,
                number=call.number,
                contact=call.contact,
                team=team,
                reason=reason,
                note=note,
                created_at=at,
                due_at=self.calendar.after(at, seconds),
                soon_at=self.calendar.after(at, seconds * 0.8),
            )
        self.changed = True

    def _close_callbacks(self, call: Call, user) -> None:
        """We talked to them, so nobody has to call back any more."""
        rows = Callback.objects.for_org(self.org).filter(status="open", number_bidx=phone_index(call.number))
        rows.update(status="done", done_at=self.now, done_by=user)


def simulate_incoming(
    engine: Engine, number: str, *, keys: str = "", ignore_hours: bool = False, sim=None
) -> Call:
    """An invented call, reported the way a provider would: INCOMING, then one DIGIT per key."""
    ref = new_ref()
    call = engine.handle_event(
        ProviderEvent(
            INCOMING,
            ref,
            engine.now,
            number=number,
            extra={"ignore_hours": ignore_hours, "sim": sim or {}},
        )
    )
    for key in keys:
        engine.handle_event(ProviderEvent(DIGIT, ref, engine.now, digit=key))
    return Call.objects.for_org(engine.org).get(pk=call.pk)
