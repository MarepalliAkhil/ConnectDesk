from django.conf import settings
from django.db import models
from django.utils import timezone

from contacts.models import Contact
from inbox.models import Conversation, Priority
from orgs.scoping import OrgModel
from teams.models import Team


class Status(models.TextChoices):
    NEW = "new", "New"
    OPEN = "open", "Open"
    PENDING = "pending", "Pending customer"
    ON_HOLD = "on_hold", "On hold"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"


DONE = (Status.RESOLVED, Status.CLOSED)


class TicketType(models.TextChoices):
    QUESTION = "question", "Question"
    PROBLEM = "problem", "Problem"
    REQUEST = "request", "Request"
    COMPLAINT = "complaint", "Complaint"
    SALES = "sales", "Sales enquiry"


class SlaPolicy(OrgModel):
    """Targets for one priority, in business minutes (docs/SLA.md)."""

    priority = models.CharField(max_length=10, choices=Priority.choices)
    first_response_minutes = models.PositiveIntegerField()
    resolution_minutes = models.PositiveIntegerField()

    class Meta(OrgModel.Meta):
        constraints = [models.UniqueConstraint(fields=["org", "priority"], name="uniq_sla_policy")]


class Ticket(OrgModel):
    """Every ticket has one conversation: the messages and notes are there. The clock's rules are in sla.py;
    the `_at` columns below hold its results, so lists and the tick can filter in the database."""

    number = models.PositiveIntegerField()
    conversation = models.OneToOneField(Conversation, on_delete=models.CASCADE, related_name="ticket")
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="+")
    subject = models.CharField(max_length=200)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    type = models.CharField(max_length=10, choices=TicketType.choices, default=TicketType.QUESTION)
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="+")
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    merged_into = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    # The clock. Targets and results are in business seconds.
    first_target = models.PositiveIntegerField(default=0)
    resolution_target = models.PositiveIntegerField(default=0)
    pauses = models.JSONField(default=list, blank=True)  # [[start, end or null], ...] in ISO time
    first_soon_at = models.DateTimeField(null=True, blank=True)
    first_due_at = models.DateTimeField(null=True, blank=True)
    resolution_soon_at = models.DateTimeField(null=True, blank=True)
    resolution_due_at = models.DateTimeField(null=True, blank=True)
    first_responded_at = models.DateTimeField(null=True, blank=True)
    first_response_seconds = models.PositiveIntegerField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_seconds = models.PositiveIntegerField(null=True, blank=True)
    # Each warning and escalation goes out once.
    first_warned = models.BooleanField(default=False)
    first_escalated = models.BooleanField(default=False)
    resolution_warned = models.BooleanField(default=False)
    resolution_escalated = models.BooleanField(default=False)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["org", "number"], name="uniq_ticket_number")]
        indexes = [
            models.Index(fields=["org", "status"], name="ticket_org_status"),
            models.Index(fields=["first_soon_at"], name="ticket_first_soon"),
            models.Index(fields=["resolution_soon_at"], name="ticket_resolution_soon"),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.subject}"

    @property
    def code(self) -> str:
        return f"CD-{self.number:06d}"

    @property
    def is_done(self) -> bool:
        return self.status in DONE


class Survey(OrgModel):
    """A satisfaction survey sent when a ticket is resolved. Only the hash of its link is stored."""

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="surveys")
    # Who solved it, kept even when the ticket is assigned to someone else later.
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    token_hash = models.CharField(max_length=64, unique=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    comment = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta(OrgModel.Meta):
        ordering = ["-created_at"]
