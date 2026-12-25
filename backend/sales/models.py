from django.conf import settings
from django.db import models
from django.utils import timezone

from calls.models import Call
from contacts.models import Contact, email_index, phone_index
from core.fields import EncryptedTextField
from orgs.scoping import OrgModel

USER = settings.AUTH_USER_MODEL


class Stage(models.TextChoices):
    NEW = "new", "New"
    CONTACTED = "contacted", "Contacted"
    INTERESTED = "interested", "Interested"
    FOLLOW_UP = "follow_up", "Follow-up"
    CONVERTED = "converted", "Converted"
    LOST = "lost", "Lost"


FINISHED = (Stage.CONVERTED, Stage.LOST)


class Outcome(models.TextChoices):
    CONNECTED = "connected", "Connected"
    NO_ANSWER = "no_answer", "No answer"
    BUSY = "busy", "Busy"
    SWITCHED_OFF = "switched_off", "Switched off"
    CALLBACK = "callback", "Callback requested"
    INTERESTED = "interested", "Interested"
    NOT_INTERESTED = "not_interested", "Not interested"
    CONVERTED = "converted", "Converted"
    WRONG_NUMBER = "wrong_number", "Wrong number"


# Nobody was reached: the simulated line reports these by itself.
NOT_REACHED = (Outcome.NO_ANSWER, Outcome.BUSY, Outcome.SWITCHED_OFF)


class Priority(models.IntegerChoices):
    HIGH = 1, "High"
    NORMAL = 2, "Normal"
    LOW = 3, "Low"


class Lead(OrgModel):
    """Somebody who might become a customer. Phone and email are encrypted, as a contact's are."""

    name = models.CharField(max_length=160)
    phone = EncryptedTextField(blank=True, default="")
    phone_bidx = models.CharField(max_length=64, blank=True, default="", db_index=True)
    email = EncryptedTextField(blank=True, default="")
    email_bidx = models.CharField(max_length=64, blank=True, default="", db_index=True)
    company = models.CharField(max_length=160, blank=True, default="")
    source = models.CharField(max_length=80, blank=True, default="")
    # Where the permission to call came from ("Signed up at the fair"). Without it the dialer does not call.
    consent_source = models.CharField(max_length=160, blank=True, default="")
    consent_at = models.DateField(null=True, blank=True)
    time_zone = models.CharField(max_length=64, default="Asia/Kolkata")
    owner = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    stage = models.CharField(max_length=12, choices=Stage.choices, default=Stage.NEW)
    tags = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True, default="")
    # Desk AI lead score (deskai/coaching.py): 0..100, and [{"text", "points"}] that add up to it.
    score = models.PositiveSmallIntegerField(default=0)
    score_reasons = models.JSONField(default=list, blank=True)
    contact = models.ForeignKey(Contact, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at", "name"]
        indexes = [models.Index(fields=["org", "stage"], name="lead_org_stage")]

    def __str__(self) -> str:
        return self.name

    @property
    def first_name(self) -> str:
        return (self.name.split() or [""])[0]

    def save(self, *args, **kwargs):
        self.phone_bidx, self.email_bidx = phone_index(self.phone), email_index(self.email)
        super().save(*args, **kwargs)


class Campaign(OrgModel):
    name = models.CharField(max_length=120)
    script = models.TextField(blank=True, default="")
    # In each lead's own time zone.
    window_start = models.CharField(max_length=5, default="09:00")
    window_end = models.CharField(max_length=5, default="21:00")
    active = models.BooleanField(default=True)
    order = models.CharField(max_length=6, default="added")  # "added" or "score": who the dialer calls first
    created_at = models.DateTimeField(default=timezone.now)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["org", "name"], name="uniq_campaign_name")]

    def __str__(self) -> str:
        return self.name


class CampaignRep(OrgModel):
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="reps")
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["campaign", "user"], name="uniq_campaign_rep")]


class EntryStatus(models.TextChoices):
    WAITING = "waiting", "Waiting"
    DONE = "done", "Done"
    SKIPPED = "skipped", "Skipped"


class CampaignLead(OrgModel):
    """A lead's place in a campaign: whose list it is on, how often it was tried, why it was skipped."""

    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="entries")
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="+")
    rep = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    position = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=8, choices=EntryStatus.choices, default=EntryStatus.WAITING)
    attempts = models.PositiveIntegerField(default=0)
    next_try_at = models.DateTimeField(null=True, blank=True)
    skip_reason = models.CharField(max_length=160, blank=True, default="")

    class Meta(OrgModel.Meta):
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["campaign", "lead"], name="uniq_campaign_lead")]
        indexes = [models.Index(fields=["campaign", "rep", "status", "position"], name="campaign_queue")]


class Attempt(OrgModel):
    """One sales call to a lead and what came of it."""

    call = models.OneToOneField(Call, on_delete=models.CASCADE, related_name="attempt")
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="+")
    campaign = models.ForeignKey(Campaign, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    rep = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    follow_up = models.ForeignKey(
        "FollowUp", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    outcome = models.CharField(max_length=14, choices=Outcome.choices, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["org", "rep", "-created_at"], name="attempt_rep_recent")]


class OutcomeRule(OrgModel):
    """What an outcome does: the stage the lead moves to, and whether and when it is tried again."""

    outcome = models.CharField(max_length=14, choices=Outcome.choices)
    stage = models.CharField(max_length=12, choices=Stage.choices, blank=True, default="")  # "": stays
    retry_minutes = models.PositiveIntegerField(default=0)  # 0: not again in this campaign
    max_attempts = models.PositiveIntegerField(default=3)

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org", "outcome"], name="uniq_outcome_rule")]


class FollowUp(OrgModel):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="+")
    rep = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    campaign = models.ForeignKey(Campaign, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    due_at = models.DateTimeField()
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, default=Priority.NORMAL)
    note = models.CharField(max_length=300, blank=True, default="")
    status = models.CharField(
        max_length=10,
        choices=[("open", "Open"), ("done", "Done"), ("cancelled", "Cancelled")],
        default="open",
    )
    created_at = models.DateTimeField(default=timezone.now)
    done_at = models.DateTimeField(null=True, blank=True)
    reminded = models.BooleanField(default=False)

    class Meta(OrgModel.Meta):
        ordering = ["due_at", "priority"]
        indexes = [models.Index(fields=["status", "due_at"], name="follow_up_due")]


class DialerSession(OrgModel):
    """A rep working through a campaign. One each."""

    rep = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="+")
    state = models.CharField(
        max_length=8,
        choices=[("running", "Running"), ("paused", "Paused"), ("ended", "Ended")],
        default="running",
    )
    started_at = models.DateTimeField(default=timezone.now)
    skipped = models.JSONField(default=list, blank=True)  # the latest [{"lead", "name", "reason"}, ...]

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org", "rep"], name="uniq_dialer_session")]
