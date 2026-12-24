from django.conf import settings
from django.db import models
from django.utils import timezone

from contacts.models import Contact, phone_index
from core.fields import EncryptedTextField
from orgs.scoping import OrgModel
from teams.models import Team

USER = settings.AUTH_USER_MODEL


class AfterHours(models.TextChoices):
    VOICEMAIL = "voicemail", "Take a voicemail"
    CALLBACK = "callback", "Offer to call back"


class CallSettings(OrgModel):
    """One row per organisation. The engine locks it, so the calls of one business are routed one step at a
    time (calls/engine.py)."""

    wrap_up_seconds = models.PositiveIntegerField(default=30)
    ring_seconds = models.PositiveIntegerField(default=20)
    # Service level: the share of calls answered within this many seconds.
    service_level_seconds = models.PositiveIntegerField(default=20)
    after_hours = models.CharField(max_length=10, choices=AfterHours.choices, default=AfterHours.VOICEMAIL)
    callback_minutes = models.PositiveIntegerField(default=60)  # business minutes to call somebody back
    auto_calls = models.BooleanField(default=False)  # the tick invents a few calls (demo)
    ivr = models.JSONField(default=dict, blank=True)  # the menu tree, see calls/ivr.py

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org"], name="uniq_call_settings")]


class CallQueue(OrgModel):
    """The waiting line of a team."""

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="+")
    priority = models.PositiveSmallIntegerField(default=3)  # 1 is answered first
    max_wait_seconds = models.PositiveIntegerField(default=120)
    overflow_team = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # After this long the caller may ask to be called back. 0: never offered.
    callback_after_seconds = models.PositiveIntegerField(default=60)

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org", "team"], name="uniq_call_queue")]


class State(models.TextChoices):
    AVAILABLE = "available", "Available"
    ON_CALL = "on_call", "On a call"
    WRAP_UP = "wrap_up", "Wrap-up"
    BREAK = "break", "On a break"
    OFFLINE = "offline", "Offline"


class AgentState(OrgModel):
    """What a person is doing now. No row means offline and never seen."""

    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    state = models.CharField(max_length=10, choices=State.choices, default=State.OFFLINE)
    since = models.DateTimeField(default=timezone.now)
    wrap_until = models.DateTimeField(null=True, blank=True)
    resume = models.CharField(max_length=10, choices=State.choices, default=State.AVAILABLE)  # after a call

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org", "user"], name="uniq_agent_state")]


class AgentStateLog(OrgModel):
    """How long each state lasted. The open row (no end) is the current one."""

    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    state = models.CharField(max_length=10, choices=State.choices)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta(OrgModel.Meta):
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["org", "user", "-started_at"], name="state_log_recent")]


class Direction(models.TextChoices):
    INCOMING = "incoming", "Incoming"
    OUTGOING = "outgoing", "Outgoing"


class CallStatus(models.TextChoices):
    IVR = "ivr", "In the menu"
    QUEUED = "queued", "Waiting"
    RINGING = "ringing", "Ringing"
    DIALING = "dialing", "Dialling"
    ACTIVE = "active", "Talking"
    ENDED = "ended", "Ended"


LIVE = [s for s in CallStatus.values if s != CallStatus.ENDED]
WITH_AGENT = [CallStatus.RINGING, CallStatus.DIALING, CallStatus.ACTIVE]


class Result(models.TextChoices):
    ANSWERED = "answered", "Answered"
    ABANDONED = "abandoned", "Caller hung up"
    MISSED = "missed", "Nobody answered"
    VOICEMAIL = "voicemail", "Voicemail"
    CALLBACK = "callback", "Asked for a callback"
    MESSAGE = "message", "Heard a message"
    NO_ANSWER = "no_answer", "No answer"
    BUSY = "busy", "Busy"
    SWITCHED_OFF = "switched_off", "Switched off"
    CANCELLED = "cancelled", "Cancelled"


class Disposition(models.TextChoices):
    RESOLVED = "resolved", "Resolved"
    FOLLOW_UP = "follow_up", "Follow-up needed"
    ESCALATED = "escalated", "Escalated"
    INFORMATION = "information", "Information given"
    SALES = "sales", "Sales enquiry"
    WRONG_NUMBER = "wrong_number", "Wrong number"
    NUISANCE = "nuisance", "Nuisance call"


class Call(OrgModel):
    """One call, from the first ring to the wrap-up. Every call is simulated for now (`provider`)."""

    provider = models.CharField(max_length=30)
    provider_ref = models.CharField(max_length=80, unique=True)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    status = models.CharField(max_length=10, choices=CallStatus.choices)
    result = models.CharField(max_length=12, choices=Result.choices, blank=True, default="")
    number = EncryptedTextField(blank=True, default="")
    number_bidx = models.CharField(max_length=64, blank=True, default="", db_index=True)
    # A name for the screen when there is no contact: a lead's.
    caller_name = models.CharField(max_length=160, blank=True, default="")
    contact = models.ForeignKey(Contact, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    team = models.ForeignKey(Team, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    agent = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    created_at = models.DateTimeField(default=timezone.now)
    ivr_path = models.JSONField(default=list, blank=True)  # [{"digit": "1", "label": "Billing"}, ...]
    ivr_menu = models.CharField(max_length=40, blank=True, default="")
    ivr_since = models.DateTimeField(null=True, blank=True)
    entered_at = models.DateTimeField(null=True, blank=True)  # first joined a queue
    queued_at = models.DateTimeField(null=True, blank=True)  # joined the current one
    overflowed = models.BooleanField(default=False)
    declined_by = models.JSONField(default=list, blank=True)  # user ids this call no longer rings at
    ring_started_at = models.DateTimeField(null=True, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    talk_seconds = models.PositiveIntegerField(default=0)
    muted = models.BooleanField(default=False)
    held_since = models.DateTimeField(null=True, blank=True)
    hold_seconds = models.PositiveIntegerField(default=0)
    # A warm transfer: the colleague who is asked first, while the caller is on hold.
    consult = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    consult_since = models.DateTimeField(null=True, blank=True)
    consult_joined = models.BooleanField(default=False)
    transfers = models.JSONField(default=list, blank=True)  # [{"kind", "from", "to", "at"}, ...] with names

    disposition = models.CharField(max_length=14, choices=Disposition.choices, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    transcript = models.JSONField(default=list, blank=True)  # an invented sample, see calls/transcripts.py
    wrapped_up_at = models.DateTimeField(null=True, blank=True)
    # The line in the inbox and in the contact's history.
    log = models.OneToOneField(
        "inbox.CallLog", null=True, blank=True, on_delete=models.SET_NULL, related_name="call"
    )
    # Only the simulated provider reads this: how the invented caller behaves.
    sim = models.JSONField(default=dict, blank=True)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["org", "-created_at"], name="call_org_recent"),
            models.Index(fields=["org", "status"], name="call_org_status"),
        ]
        constraints = [
            # Nobody has two calls at once, whatever the code does.
            models.UniqueConstraint(
                fields=["org", "agent"],
                condition=models.Q(status__in=["ringing", "dialing", "active"]),
                name="uniq_live_call_per_agent",
            )
        ]

    def save(self, *args, **kwargs):
        self.number_bidx = phone_index(self.number)
        super().save(*args, **kwargs)


class CallbackReason(models.TextChoices):
    ABANDONED = "abandoned", "Hung up while waiting"
    MISSED = "missed", "Nobody answered"
    REQUESTED = "requested", "Asked to be called back"
    VOICEMAIL = "voicemail", "Left a voicemail"
    AFTER_HOURS = "after_hours", "Called outside opening hours"


class Callback(OrgModel):
    """Somebody we owe a call. The same number waits only once per team."""

    call = models.ForeignKey(Call, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    number = EncryptedTextField()
    number_bidx = models.CharField(max_length=64, db_index=True)
    contact = models.ForeignKey(Contact, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="+")
    reason = models.CharField(max_length=12, choices=CallbackReason.choices)
    note = models.TextField(blank=True, default="")
    times = models.PositiveIntegerField(default=1)  # how often they tried
    status = models.CharField(
        max_length=10,
        choices=[("open", "Open"), ("done", "Done"), ("cancelled", "Cancelled")],
        default="open",
    )
    assignee = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    due_at = models.DateTimeField()  # in business time, like a ticket's targets
    soon_at = models.DateTimeField()
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    alerted = models.BooleanField(default=False)  # the supervisors heard that it is late, once

    class Meta(OrgModel.Meta):
        ordering = ["due_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["org", "team", "number_bidx"],
                condition=models.Q(status="open"),
                name="uniq_open_callback",
            )
        ]

    def save(self, *args, **kwargs):
        self.number_bidx = phone_index(self.number)
        super().save(*args, **kwargs)


class DoNotCall(OrgModel):
    """Numbers nobody here may dial, in campaigns or by hand."""

    number = EncryptedTextField()
    number_bidx = models.CharField(max_length=64)
    reason = models.CharField(max_length=160, blank=True, default="")
    added_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["org", "number_bidx"], name="uniq_do_not_call")]

    def save(self, *args, **kwargs):
        self.number_bidx = phone_index(self.number)
        super().save(*args, **kwargs)
