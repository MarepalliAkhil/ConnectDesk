import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

from contacts.models import Contact
from core.fields import EncryptedTextField
from orgs.scoping import OrgModel
from teams.models import Team


class Channel(models.TextChoices):
    EMAIL = "email", "Email"
    CHAT = "chat", "Web chat"
    PHONE = "phone", "Phone"
    FORM = "form", "Form"


class ConversationStatus(models.TextChoices):
    OPEN = "open", "Open"
    PENDING = "pending", "Pending customer"
    CLOSED = "closed", "Closed"


class Priority(models.TextChoices):
    LOW = "low", "Low"
    NORMAL = "normal", "Normal"
    HIGH = "high", "High"
    URGENT = "urgent", "Urgent"


def new_thread_token() -> str:
    return secrets.token_hex(10)


class Conversation(OrgModel):
    """One exchange with a customer, on one channel. When it has a ticket, the ticket decides the status,
    priority, team and assignee and copies them here (tickets.services), so the inbox filters both alike."""

    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="+")
    channel = models.CharField(max_length=10, choices=Channel.choices)
    subject = models.CharField(max_length=200)
    status = models.CharField(
        max_length=10, choices=ConversationStatus.choices, default=ConversationStatus.OPEN
    )
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="+")
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    tags = models.JSONField(default=list, blank=True)
    category = models.CharField(max_length=40, blank=True, default="")  # set by triage, with a person
    unread = models.BooleanField(default=False)
    # In the subject of every email, so an answer finds its way back here.
    thread_token = models.CharField(max_length=32, unique=True, default=new_thread_token)
    # SHA-256 of the secret a chat visitor's browser holds.
    visitor_hash = models.CharField(max_length=64, blank=True, default="", db_index=True)
    merged_into = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    preview = models.CharField(max_length=160, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    last_message_at = models.DateTimeField(default=timezone.now)

    class Meta(OrgModel.Meta):
        ordering = ["-last_message_at"]
        indexes = [models.Index(fields=["org", "-last_message_at"], name="conversation_org_recent")]

    def __str__(self) -> str:
        return self.subject


class MessageKind(models.TextChoices):
    INCOMING = "incoming", "From the customer"
    OUTGOING = "outgoing", "To the customer"
    NOTE = "note", "Internal note"


class Message(OrgModel):
    """`note` messages are for the team only: `services.customer_messages` is the one way out to a
    customer, and it leaves them out."""

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    kind = models.CharField(max_length=10, choices=MessageKind.choices)
    author = models.ForeignKey(  # empty for the customer
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta(OrgModel.Meta):
        ordering = ["created_at"]
        indexes = [models.Index(fields=["conversation", "created_at"], name="message_in_order")]


class CallDirection(models.TextChoices):
    INCOMING = "incoming", "Incoming"
    OUTGOING = "outgoing", "Outgoing"


class CallOutcome(models.TextChoices):
    ANSWERED = "answered", "Answered"
    NO_ANSWER = "no_answer", "No answer"
    BUSY = "busy", "Busy"
    VOICEMAIL = "voicemail", "Left a voicemail"
    CALLBACK = "callback", "Call back later"


class CallLog(OrgModel):
    """A phone call written down by hand. Nothing here dials."""

    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="+")
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="calls")
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    direction = models.CharField(max_length=10, choices=CallDirection.choices)
    number = EncryptedTextField(blank=True, default="")
    duration_seconds = models.PositiveIntegerField(default=0)
    outcome = models.CharField(max_length=10, choices=CallOutcome.choices)
    notes = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(default=timezone.now)

    class Meta(OrgModel.Meta):
        ordering = ["-started_at"]


class CannedResponse(OrgModel):
    title = models.CharField(max_length=80)
    body = models.TextField()

    class Meta(OrgModel.Meta):
        ordering = ["title"]
        constraints = [models.UniqueConstraint(fields=["org", "title"], name="uniq_canned_title")]


class SavedView(OrgModel):
    """A person's own filters of the inbox, with a name. Shared with a team, its members see it too."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=60)
    filters = models.JSONField(default=dict)
    pinned = models.BooleanField(default=False)
    team = models.ForeignKey(Team, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta(OrgModel.Meta):
        ordering = ["-pinned", "name"]
