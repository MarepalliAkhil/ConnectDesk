"""Nothing here stores a raw prompt. Conversation memory and proposal arguments are encrypted; the call log
keeps a hash of the question, counts and outcomes only."""

from decimal import Decimal

from django.conf import settings
from django.db import models

from core.fields import EncryptedTextField
from orgs.scoping import OrgModel


class AISettings(OrgModel):
    """One row per organisation. Everything is off until an admin turns it on; every change is audited."""

    enabled = models.BooleanField(default=False)
    agents = models.JSONField(default=dict, blank=True)  # agent -> bool; missing means off
    per_user_daily_requests = models.PositiveIntegerField(default=30)
    org_daily_requests = models.PositiveIntegerField(default=300)
    # In the currency of shared/product.json. AI_PLATFORM_MONTHLY_BUDGET caps all organisations together.
    monthly_budget = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("200"))
    timeout_seconds = models.PositiveSmallIntegerField(default=20)
    retries = models.PositiveSmallIntegerField(default=1)
    breaker_failures = models.PositiveSmallIntegerField(default=3)
    breaker_cooldown_seconds = models.PositiveIntegerField(default=300)
    max_tool_calls = models.PositiveSmallIntegerField(default=4)
    max_output_tokens = models.PositiveIntegerField(default=700)
    memory_turns = models.PositiveSmallIntegerField(default=6)
    budget_shutoff_month = models.CharField(max_length=7, blank=True, default="")  # "2026-12"
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org"], name="uniq_ai_settings")]


class Outcome(models.TextChoices):
    OK = "ok", "Answered by the model"
    TEMPLATE = "template", "Model answer replaced by the tools' own summary (number check)"
    REFUSED = "refused", "Refused (safety)"
    OFF = "off", "Switched off: basic mode"
    AGENT_OFF = "agent_off", "This agent is switched off: basic mode"
    CONSENT = "consent", "No consent yet"
    USER_CAP = "user_cap", "The person's daily limit: basic mode"
    ORG_CAP = "org_cap", "The organisation's daily limit: basic mode"
    BUDGET = "budget", "Monthly budget reached: basic mode"
    BREAKER = "breaker", "Paused after failures: basic mode"
    ERROR = "error", "Provider error: basic mode"
    NO_AGENT = "no_agent", "No agent for this role: basic mode"


class AICall(OrgModel):
    """One turn. Only a hash of the question is kept: never the question itself or personal data."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    role = models.CharField(max_length=20)
    agent = models.CharField(max_length=20, blank=True, default="")
    provider = models.CharField(max_length=30, blank=True, default="")
    model = models.CharField(max_length=80, blank=True, default="")
    tools = models.JSONField(default=list, blank=True)
    outcome = models.CharField(max_length=12)  # an Outcome value
    latency_ms = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("0"))
    input_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]


class ToolOutcome(models.TextChoices):
    OK = "ok", "Ran"
    PROPOSAL = "proposal", "Card created (needs the person's Confirm)"
    NOT_OFFERED = "not_offered", "Not one of this person's tools"
    DENIED = "denied", "Refused: permission, ownership or not asked for"
    INVALID = "invalid", "Refused: arguments failed validation"
    ERROR = "error", "Failed"


class AIToolCall(models.Model):
    call = models.ForeignKey(AICall, on_delete=models.CASCADE, related_name="tool_calls")
    tool = models.CharField(max_length=60)
    outcome = models.CharField(max_length=12)  # a ToolOutcome value
    latency_ms = models.PositiveIntegerField(default=0)


class AIConsent(models.Model):
    """The first-use notice, accepted per person and version; withdrawing keeps the row with a time."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_consents")
    version = models.CharField(max_length=20)
    accepted_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-accepted_at", "-pk"]


class AIMemory(OrgModel):
    """Recent turns of one person in one organisation, encrypted; they can clear it at any time."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    messages = EncryptedTextField(blank=True, default="[]")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org", "user"], name="uniq_ai_memory")]


class ProposalStatus(models.TextChoices):
    PENDING = "pending", "Waiting for your Confirm"
    DONE = "done", "Confirmed and done"
    CANCELLED = "cancelled", "Cancelled"
    EXPIRED = "expired", "Expired"
    FAILED = "failed", "Could not be done"


class AIProposal(OrgModel):
    """A change the model suggested. Nothing happens until the person presses Confirm; then it runs
    through the normal service, with the same permission checks as the normal screen."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    tool = models.CharField(max_length=60)
    args = EncryptedTextField(default="{}")
    summary = models.TextField()  # the whole card text the person confirms
    status = models.CharField(max_length=10, choices=ProposalStatus.choices, default=ProposalStatus.PENDING)
    result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]
