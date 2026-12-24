# ruff: noqa: E501  (the demo texts stay on one line each)
"""Demo conversations, tickets, calls, canned responses and ratings.

The clocks are worked back from now along the opening hours, so some tickets are close to their deadline and
some are past it whenever the demo is rebuilt. Rows are written directly, not through the services: nobody
should be emailed about a made-up past."""

import random
import secrets
from datetime import date, timedelta

from django.conf import settings
from django.utils import timezone

from contacts.models import Contact
from inbox.models import CallLog, CannedResponse, Conversation, Message
from teams import services as teams
from teams.models import DeskSettings, Holiday, TeamMember

from . import sla
from .models import DONE, Survey, Ticket
from .services import CONVERSATION_STATUS, _hash

CANNED = [
    (
        "Greeting",
        "Hello {contact.first_name}, thank you for writing to {business.name}. I am {agent.first_name} and I "
        "will look into this for you.",
    ),
    (
        "Ask for details",
        "Hello {contact.first_name}, could you send a photo and tell me when it started? I have noted it "
        "under {ticket.number}.",
    ),
    (
        "Refund started",
        "Hello {contact.first_name}, the refund is on its way and reaches your account in 5 to 7 working "
        "days. Your reference is {ticket.number}.",
    ),
    (
        "Visit booked",
        "Hello {contact.first_name}, a visit is booked for tomorrow between 10 am and 1 pm. The technician "
        "calls before coming.",
    ),
    (
        "Solved?",
        "Hello {contact.first_name}, is everything working now? If so, I will close {ticket.number}.",
    ),
]
# (team, type, subject, what the customer wrote, the answer, what the customer wrote next)
TOPICS = {
    "bluekite": [
        ("Support", "problem", "Router light is red since morning", "The internet stopped at 8 am and the router light is red. I restarted it twice.", "Sorry about this. I can see your line is down. Please check that the thin green cable is firmly in.", "The cable is fine. The light is still red."),
        ("Support", "problem", "Slow speed every evening", "From 7 to 10 pm I get 8 Mbps on a 100 Mbps plan.", "Thank you for the times, that helps. Please run a test by cable tonight and send me the number.", "By cable it was 11 Mbps at 8.30 pm."),
        ("Billing", "complaint", "Charged twice this month", "My card was charged twice for the same bill.", "I can see both payments. The second one will be returned.", "Thank you. How long will it take?"),
        ("Billing", "question", "Invoice with our tax number", "Please add our tax number to the last three invoices.", "Please send the number and the registered name.", "Sent just now from this address."),
        ("Sales", "sales", "Upgrade to 300 Mbps", "What would it cost to move to 300 Mbps, and is there a new contract?", "It is a price change only, with no new contract. Shall I send the details?", "Yes please, and the date it would start."),
        ("Support", "request", "Moving to a new flat", "We move on the 28th. Can the connection move with us?", "It can. Please share the new address and I will check the fibre there.", "It is two streets away, near the park gate."),
        ("Support", "question", "How to change the Wi-Fi password", "I want to change the Wi-Fi password but cannot open the page.", "Open the router page from a phone on the same Wi-Fi. I have sent the steps.", "It worked, thank you!"),
        ("Sales", "sales", "Connection for a second branch", "We are opening a second branch and need the same plan there.", "Congratulations. For two sites there is a joint price. When do you open?", "In the first week of next month."),
        ("Support", "complaint", "Technician did not come", "I took half a day off and nobody came.", "I am sorry. That should not happen. I am calling the field team now.", "Please make sure someone comes tomorrow."),
        ("Support", "problem", "Video calls keep dropping", "My calls freeze every few minutes, even next to the router.", "Let us move the router to a quieter channel. May I do it now? You will be offline for a minute.", "Yes, go ahead."),
    ],
    "marigold": [
        ("Support", "problem", "Mixer jar leaks from the base", "The big jar leaks when it is more than half full.", "That is usually the ring under the blade. Could you send a photo of the base?", "Photo sent. The ring looks torn."),
        ("Support", "complaint", "Wrong colour delivered", "I ordered the blue casserole and got the red one.", "Sorry about the mix-up. A blue one leaves today. Keep the red one until the courier comes.", "Thank you, that was quick."),
        ("Billing", "question", "Refund for a cancelled order", "I cancelled on Monday and have not seen the money.", "The refund left us on Tuesday. Banks need up to a week.", "Got it, I will wait."),
        ("Sales", "sales", "Forty steel lunch boxes for our staff", "We need forty lunch boxes with our logo. Is that possible?", "It is, from twenty-five pieces. Shall I send a sample photo?", "Yes, and the price for forty and for sixty."),
        ("Support", "request", "Warranty card is missing", "The box had no warranty card.", "Your order number is enough for the warranty. I have registered it for two years.", "Perfect, thank you."),
        ("Support", "question", "Is the pan safe for induction?", "Does the 28 cm pan work on an induction stove?", "Yes, it has a steel base. Use a ring of at least 18 cm.", "Great, ordering now."),
        ("Sales", "sales", "Wholesale price list", "Please send your price list for restaurants.", "Happy to. How many outlets do you buy for?", "Three now, five by summer."),
        ("Billing", "complaint", "Discount code did not work", "The festival code was refused at the last step.", "The code had a typing error on our page. I will return the difference.", "Thanks for sorting it out."),
        ("Support", "problem", "Pressure cooker handle is loose", "The handle moves when I lift the cooker. It feels unsafe.", "Please stop using it for now. A new handle is on its way today.", "Will wait for it."),
    ],
}  # fmt: skip
# How far each ticket is: (status, answered, share of the target used up). The share is of the first answer's
# target while nobody has answered, and of the solution's target after that.
TICKETS = {
    "bluekite": [
        ("new", False, 0.2), ("new", False, 0.88), ("new", False, 0.9), ("new", False, 1.6), ("new", False, 0.45),
        ("open", True, 0.3), ("open", True, 0.55), ("open", True, 0.86), ("open", True, 0.92), ("open", True, 1.2),
        ("open", True, 1.5), ("open", True, 0.4), ("pending", True, 0.4), ("pending", True, 0.65),
        ("pending", True, 0.25), ("on_hold", True, 0.5), ("on_hold", True, 0.7), ("resolved", True, 0.6),
        ("resolved", True, 0.35), ("resolved", True, 0.8), ("resolved", True, 1.3), ("resolved", True, 0.5),
        ("closed", True, 0.4), ("closed", True, 0.7), ("closed", True, 0.9), ("closed", True, 0.3),
        ("closed", True, 1.1),
    ],
    "marigold": [
        ("new", False, 0.3), ("new", False, 0.87), ("new", False, 1.4), ("open", True, 0.35), ("open", True, 0.9),
        ("open", True, 1.25), ("open", True, 0.5), ("pending", True, 0.45), ("pending", True, 0.3),
        ("on_hold", True, 0.6), ("resolved", True, 0.5), ("resolved", True, 0.75), ("resolved", True, 0.4),
        ("resolved", True, 1.15), ("closed", True, 0.65), ("closed", True, 0.3), ("closed", True, 0.85),
        ("closed", True, 0.5),
    ],
}  # fmt: skip
# Conversations without a ticket: (channel, status, assigned, answered)
LOOSE = {
    "bluekite": [
        ("chat", "open", False, False), ("chat", "open", False, False), ("chat", "open", True, True),
        ("chat", "closed", True, True), ("email", "open", False, False), ("email", "pending", True, True),
        ("phone", "closed", True, False), ("phone", "closed", True, False), ("phone", "open", True, False),
    ],
    "marigold": [
        ("chat", "open", False, False), ("chat", "open", True, True), ("email", "open", False, False),
        ("email", "closed", True, True), ("phone", "closed", True, False), ("phone", "open", True, False),
    ],
}  # fmt: skip
CHANNELS = ("email", "form", "email", "chat", "phone", "email", "form", "chat")
PRIORITIES = ("normal", "high", "normal", "urgent", "low", "normal", "high")
RATINGS = [
    (5, "Quick and friendly, thank you."),
    (4, ""),
    (5, "Solved in one go."),
    (2, "It took three messages before someone understood me."),
    (4, "Good, but I waited a while for the first answer."),
    (5, ""),
    (3, "Fine in the end."),
]


class _Builder:
    def __init__(self, ctx):
        self.ctx, self.org, self.now = ctx, ctx.org, timezone.now()
        self.random = random.Random(ctx.business)  # noqa: S311 - the same demo every time
        self.contacts = list(Contact.objects.for_org(ctx.org).order_by("created_at"))
        self.teams = {t.name: t for t in teams.teams(ctx.org)}
        self.staff = {
            "Support": [ctx.users["agent"], ctx.users["supervisor"]],
            "Billing": [ctx.users["agent"]],
            "Sales": [ctx.users["sales_rep"]],
        }
        self.numbers = 0
        self.turn = 0

    # -------------------------------------------------------- settings
    def desk(self) -> None:
        row = teams.desk_settings(self.org)
        row.public_key = f"demo-{self.ctx.business}"
        week = {str(day): ["09:00", "18:00"] for day in range(5)}
        row.hours = {**week, "5": ["10:00", "14:00"]} if self.ctx.is_main else week
        row.greeting = f"Hello! You are talking to {self.org.name}. How can we help?"
        row.save()
        for team, people in self.staff.items():
            for person in people:
                TeamMember.objects.for_org(self.org).create(team=self.teams[team], user=person)
        support = self.teams["Support"]
        support.auto_assign = True
        support.save()
        year = self.now.year
        for month, day, name in (
            (1, 26, "Republic Day"),
            (8, 15, "Independence Day"),
            (10, 2, "Gandhi Jayanti"),
        ):
            when = date(year, month, day)
            when = when if when >= self.now.date() else date(year + 1, month, day)
            Holiday.objects.for_org(self.org).create(date=when, name=name)
        for title, body in CANNED:
            CannedResponse.objects.for_org(self.org).create(title=title, body=body)
        self.clock = sla.desk_for(self.org)

    # -------------------------------------------------------- pieces
    def topic(self):
        topics = TOPICS[self.ctx.business]
        self.turn += 1
        return topics[(self.turn - 1) % len(topics)]

    def conversation(self, topic, channel, created, **fields) -> Conversation:
        contact = self.contacts[(self.turn * 5) % (len(self.contacts) - 1)]
        return Conversation.objects.for_org(self.org).create(
            contact=contact,
            channel=channel,
            subject=topic[2],
            team=self.teams[topic[0]],
            tags=[topic[1]] if topic[1] in ("complaint", "sales") else [],
            created_at=created,
            last_message_at=created,
            **fields,
        )

    def say(self, conversation, kind, body, when, author=None) -> None:
        Message.objects.for_org(self.org).create(
            conversation=conversation, kind=kind, body=body, created_at=when, author=author
        )
        if kind != "note":
            conversation.preview = body[:160]
            conversation.last_message_at = when
            conversation.unread = kind == "incoming"
            conversation.save()

    def call(self, conversation, agent, notes, when, outcome="answered") -> None:
        incoming = self.random.random() < 0.6
        CallLog.objects.for_org(self.org).create(
            contact=conversation.contact,
            conversation=conversation,
            agent=agent,
            direction="incoming" if incoming else "outgoing",
            number=conversation.contact.phone,
            duration_seconds=self.random.randint(70, 900) if outcome == "answered" else 0,
            outcome=outcome,
            notes=notes,
            started_at=when,
        )

    # -------------------------------------------------------- tickets
    def ticket(self, i: int, status: str, answered: bool, share: float) -> Ticket:
        topic, calendar = self.topic(), self.clock.calendar
        channel, priority = CHANNELS[i % len(CHANNELS)], PRIORITIES[i % len(PRIORITIES)]
        first, solve = self.clock.targets[priority]
        done = status in DONE
        # Solved tickets ended up to four working days ago, the first few of them today.
        ended = calendar.before(self.now, 1500 + 9000 * (i % 5) ** 2) if done else self.now
        waited = 5400 if status == "pending" else 0
        created = calendar.before(ended, share * (solve if answered else first) + waited)
        people = self.staff[topic[0]]
        assignee = people[i % len(people)] if answered or i % 2 else None
        conversation = self.conversation(topic, channel, created, priority=priority, assignee=assignee)
        self.numbers += 1
        ticket = Ticket(
            org=self.org,
            number=self.numbers,
            conversation=conversation,
            contact=conversation.contact,
            subject=conversation.subject,
            status=status,
            priority=priority,
            type=topic[1],
            team=conversation.team,
            assignee=assignee,
            created_at=created,
        )
        self.say(conversation, "incoming", topic[3], created)
        if channel == "phone":
            self.call(conversation, assignee or people[0], "Wrote the ticket during the call.", created)
        if answered:
            late = 1.4 if i % 9 == 4 else self.random.uniform(0.15, 0.8)
            answer_at = min(calendar.after(created, late * first), ended)
            ticket.first_responded_at = answer_at
            self.say(conversation, "outgoing", topic[4], answer_at, assignee)
            if i % 3 == 0:
                self.say(
                    conversation,
                    "note",
                    "Checked the account history: first time this happens.",
                    answer_at,
                    assignee,
                )
            if status != "pending":
                again = answer_at + (ended - answer_at) / 2
                self.say(conversation, "incoming", topic[5], again)
        if status == "pending":
            ticket.pauses = [[calendar.before(self.now, waited).isoformat(), None]]
        if done:
            ticket.resolved_at = ended
            self.say(
                conversation,
                "outgoing",
                "This is solved on our side. Write any time if it is not.",
                ended,
                assignee,
            )
        sla.refresh(ticket, self.clock, self.now)
        # Old misses were reported long ago; the very latest is left for the next tick to escalate.
        if share > 1 and share != 1.6:
            ticket.first_warned = ticket.first_escalated = True
            ticket.resolution_warned = ticket.resolution_escalated = True
        ticket.save()
        conversation.status = CONVERSATION_STATUS.get(status, "open")
        conversation.save()
        return ticket

    def loose(self, i: int, channel: str, status: str, assigned: bool, answered: bool) -> None:
        topic = self.topic()
        people = self.staff[topic[0]]
        assignee = people[0] if assigned else None
        created = self.now - timedelta(minutes=4 + 37 * i, hours=20 * (status == "closed"))
        conversation = self.conversation(topic, channel, created, status=status, assignee=assignee)
        if channel == "phone":
            outcome = "callback" if status == "open" else self.random.choice(["answered", "voicemail"])
            self.call(conversation, assignee, topic[3], created, outcome)
            conversation.preview = topic[3][:160]
            conversation.save()
            return
        self.say(conversation, "incoming", topic[3], created)
        if answered:
            self.say(conversation, "outgoing", topic[4], created + timedelta(minutes=3), assignee)

    def ratings(self, solved: list[Ticket]) -> None:
        for ticket, (rating, comment) in zip(solved, RATINGS, strict=False):
            sent = ticket.resolved_at
            Survey.objects.for_org(self.org).create(
                ticket=ticket,
                agent=ticket.assignee,
                token_hash=_hash(secrets.token_urlsafe(32)),  # nobody holds this link
                rating=rating,
                comment=comment,
                created_at=sent,
                expires_at=sent + timedelta(days=settings.SURVEY_DAYS),
                answered_at=min(sent + timedelta(hours=2), self.now),
            )


def seed(ctx) -> int:
    plan = TICKETS[ctx.business]
    if Conversation.objects.for_org(ctx.org).exists() or CannedResponse.objects.for_org(ctx.org).exists():
        return len(plan)
    build = _Builder(ctx)
    build.desk()
    tickets = [build.ticket(i, *row) for i, row in enumerate(plan)]
    for i, row in enumerate(LOOSE[ctx.business]):
        build.loose(i, *row)
    build.ratings([t for t in tickets if t.status in DONE])
    DeskSettings.objects.for_org(ctx.org).update(next_ticket=build.numbers + 1)
    return len(plan)


def count(org) -> int:
    return Ticket.objects.for_org(org).count()
