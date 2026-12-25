"""Desk AI. Suggestions are stored only where a person has to act on them later (triage, QA, coaching);
everything else is worked out when a page asks. Nothing here changes a ticket, a call or a lead by itself:
see actions.py for the cards a person confirms."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from orgs.scoping import OrgModel

USER = settings.AUTH_USER_MODEL


class Source(models.TextChoices):
    AI = "ai", "AI model"
    RULES = "rules", "Rules (no AI)"


class DeskAISettings(OrgModel):
    """One row per organisation, changed by an admin. Missing feature keys mean on."""

    features = models.JSONField(default=dict, blank=True)
    # "env": the provider the server is configured with (AI_PROVIDER); "rules": no model at all.
    provider = models.CharField(max_length=10, default="env")
    preselect_at = models.PositiveSmallIntegerField(default=70)  # triage: ticked beforehand from here
    queue_below = models.PositiveSmallIntegerField(default=50)  # triage: to the triage queue below this
    auto_apply = models.BooleanField(default=False)  # category and tags only, never priority or closing
    auto_apply_at = models.PositiveSmallIntegerField(default=85)
    daily_calls = models.PositiveIntegerField(default=2000)  # model calls per organisation per day
    categories = models.JSONField(default=list, blank=True)  # [{"key","label","team","keywords":[...]}]
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org"], name="uniq_deskai_settings")]


class TriageStatus(models.TextChoices):
    PENDING = "pending", "Waiting for a person"
    CONFIRMED = "confirmed", "Confirmed by a person"
    DISMISSED = "dismissed", "Dismissed"


class Triage(OrgModel):
    """What triage suggests for a new conversation. A person confirms it; `applied` lists the fields that
    were auto-applied (only category and tags can be)."""

    conversation = models.OneToOneField("inbox.Conversation", on_delete=models.CASCADE, related_name="triage")
    category = models.CharField(max_length=40, blank=True, default="")
    priority = models.CharField(max_length=10, blank=True, default="")
    team = models.ForeignKey("teams.Team", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    tags = models.JSONField(default=list, blank=True)
    confidence = models.JSONField(default=dict, blank=True)  # field -> 0..100
    overall = models.PositiveSmallIntegerField(default=0)
    reasons = models.JSONField(default=list, blank=True)  # [str]
    duplicate = models.ForeignKey(
        "tickets.Ticket", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    duplicate_reason = models.CharField(max_length=200, blank=True, default="")
    source = models.CharField(max_length=6, choices=Source.choices, default=Source.RULES)
    status = models.CharField(max_length=10, choices=TriageStatus.choices, default=TriageStatus.PENDING)
    applied = models.JSONField(default=list, blank=True)
    decided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta(OrgModel.Meta):
        ordering = ["overall", "-created_at"]


class SuggestionStatus(models.TextChoices):
    SHOWN = "shown", "Shown"
    ACCEPTED = "accepted", "Accepted"
    DISMISSED = "dismissed", "Dismissed"


class Suggestion(OrgModel):
    """One suggestion shown to a person, and what they did with it: the acceptance rates of Insights.
    It keeps which feature and record, never the text."""

    feature = models.CharField(max_length=20)  # assist, triage, qa, coaching, kb
    kind = models.CharField(max_length=30)  # reply, summary, wrap_up, card:offer_callback, ...
    user = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    target = models.CharField(max_length=64, blank=True, default="")
    source = models.CharField(max_length=6, choices=Source.choices, default=Source.RULES)
    status = models.CharField(max_length=10, choices=SuggestionStatus.choices, default=SuggestionStatus.SHOWN)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]


class Scorecard(OrgModel):
    """The QA items and their weights: [{"key", "label", "weight", "hint"}]."""

    items = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org"], name="uniq_scorecard")]


class ReviewStatus(models.TextChoices):
    DRAFT = "draft", "Pre-scored, not reviewed"
    FINAL = "final", "Final"


class QAReview(OrgModel):
    """One call or chat, scored. The AI's pre-score is kept beside the scores the supervisor gives."""

    call = models.OneToOneField(
        "calls.Call", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    conversation = models.OneToOneField(
        "inbox.Conversation", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    agent = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    items = models.JSONField(default=list)  # the scorecard as it was
    ai_scores = models.JSONField(default=dict)  # key -> {"score": 0..2, "evidence": [str], "reason": str}
    scores = models.JSONField(default=dict)  # key -> 0..2, as the supervisor left them
    ai_total = models.PositiveSmallIntegerField(default=0)
    total = models.PositiveSmallIntegerField(default=0)  # 0..100, weighted
    feedback = models.TextField(blank=True, default="")
    status = models.CharField(max_length=6, choices=ReviewStatus.choices, default=ReviewStatus.DRAFT)
    source = models.CharField(max_length=6, choices=Source.choices, default=Source.RULES)
    created_at = models.DateTimeField(default=timezone.now)
    finalised_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    finalised_at = models.DateTimeField(null=True, blank=True)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]


class Objection(OrgModel):
    """A line of the objection playbook, which a supervisor edits."""

    key = models.CharField(max_length=30)
    label = models.CharField(max_length=60)
    keywords = models.JSONField(default=list)
    response = models.TextField()
    position = models.PositiveSmallIntegerField(default=0)

    class Meta(OrgModel.Meta):
        ordering = ["position", "label"]
        constraints = [models.UniqueConstraint(fields=["org", "key"], name="uniq_objection_key")]


class CallCoaching(OrgModel):
    """What was found in one sales call: objections with the playbook's answers, and a follow-up draft."""

    attempt = models.OneToOneField("sales.Attempt", on_delete=models.CASCADE, related_name="coaching")
    objections = models.JSONField(default=list)  # [{"key", "label", "quote", "response"}]
    follow_up = models.TextField(blank=True, default="")
    source = models.CharField(max_length=6, choices=Source.choices, default=Source.RULES)
    created_at = models.DateTimeField(default=timezone.now)
