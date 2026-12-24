# ruff: noqa: E501  (lists of invented names stay on one line each)
"""Demo leads, campaigns, past sales calls and follow-ups. All people are invented.

Leads live in several time zones on purpose: whatever the hour, somebody may be called, and the dialer has
reasons to show for the others."""

import random
from datetime import timedelta

from django.utils import timezone

from calls import transcripts
from calls.demo_seed import pick
from calls.models import Call, Direction, Result
from calls.providers.simulated import new_ref
from teams import services as teams
from teams.calendar import calendar_for

from . import services
from .models import Attempt, Campaign, CampaignLead, FollowUp, Lead, Outcome

LEADS = {"bluekite": 70, "marigold": 50}
CALLS = {"bluekite": 54, "marigold": 36}
FIRST = "Aarav Diya Kabir Myra Rehan Tara Vivaan Zara Nitin Sana Farhan Isha Lokesh Meghna Omkar Preeti Rohit Shreya".split()
LAST = "Agnihotri Bhalla Chandran Dalal Easwaran Fonseca Ghatak Hegde Iqbal Jain Kamath Luthra Mistry".split()
ZONES = (
    ["Asia/Kolkata"] * 11
    + ["America/New_York"] * 3
    + ["America/Los_Angeles"] * 2
    + ["Europe/London", "Australia/Sydney"]
)
SOURCES = {
    "Website form": "Ticked “call me” on the website",
    "Trade fair": "Signed at the fair stand",
    "Referral": "Agreed by message",
}
CAMPAIGN = {
    "bluekite": (
        "Fibre upgrade",
        "Hello {lead.first_name}, this is {agent.first_name} from {business.name}. Fibre has reached your street. "
        "Do you have two minutes?\n\n1. Ask what they use the internet for.\n2. Offer the 300 Mbps plan.\n"
        "3. Agree on a date for the visit, or on when to call again.",
    ),
    "marigold": (
        "Hotel and cafe buyers",
        "Hello {lead.first_name}, {agent.first_name} from {business.name} here. You asked about cookware for "
        "{lead.company}.\n\n1. Ask how many kitchens they run.\n2. Offer a sample box.\n3. Send the price list.",
    ),
}
OUTCOMES = {
    Outcome.NO_ANSWER: 20,
    Outcome.BUSY: 9,
    Outcome.SWITCHED_OFF: 5,
    Outcome.CONNECTED: 22,
    Outcome.INTERESTED: 18,
    Outcome.CALLBACK: 9,
    Outcome.NOT_INTERESTED: 9,
    Outcome.CONVERTED: 7,
    Outcome.WRONG_NUMBER: 3,
}
UNREACHED = {
    Outcome.NO_ANSWER: Result.NO_ANSWER,
    Outcome.BUSY: Result.BUSY,
    Outcome.SWITCHED_OFF: Result.SWITCHED_OFF,
}


def seed(ctx) -> int:
    planned = LEADS[ctx.business]
    if Lead.objects.for_org(ctx.org).exists() or Campaign.objects.for_org(ctx.org).exists():
        return planned
    rng, now = random.Random(f"sales-{ctx.business}"), timezone.now()  # noqa: S311 - the same every time
    reps = [ctx.users["sales_rep"], ctx.users["supervisor"]]
    leads = _leads(ctx, rng, now, planned)
    name, script = CAMPAIGN[ctx.business]
    campaign = Campaign.objects.for_org(ctx.org).create(
        name=name, script=script, created_at=now - timedelta(days=30)
    )
    for rep in reps:
        campaign.reps.create(org=ctx.org, user=rep)
    services.add_leads(campaign, leads)
    called = _past_calls(ctx, rng, now, campaign, leads, reps)
    _follow_ups(ctx, now, campaign, called, leads)
    return planned


def _leads(ctx, rng, now, count: int) -> list[Lead]:
    area, out = "60000" if ctx.is_main else "60001", []
    for i in range(count):
        first, last = FIRST[i % len(FIRST)], LAST[(i * 5) % len(LAST)]
        source = list(SOURCES)[i % 3]
        out.append(
            Lead.objects.for_org(ctx.org).create(
                name=f"{first} {last}",
                phone=f"+91 {area} {20000 + i}",  # a few of these are on the do-not-call list
                email=f"{first}.{last}{i}@mailbox.example".lower(),
                company=f"{last} {('Cafe', 'Hotel', 'Stores', 'Studio')[i % 4]}"
                if i % 2 or not ctx.is_main
                else "",
                source=source,
                consent_source="" if i % 23 == 5 else SOURCES[source],
                consent_at=(now - timedelta(days=40 + i)).date(),
                time_zone=ZONES[i % len(ZONES)],
                owner=ctx.users["sales_rep"] if i % 2 == 0 else ctx.users["supervisor"],
                tags=["warm"] if i % 6 == 0 else [],
                created_at=now - timedelta(days=32, minutes=i),
            )
        )
    return out


def _past_calls(ctx, rng, now, campaign, leads, reps) -> list[Lead]:
    """The second half of the list was called before, so the first half waits for the dialer."""
    org, calendar = ctx.org, calendar_for(ctx.org)
    sales, rules = teams.teams(org).get(name="Sales"), services.rules(org)
    entries = {e.lead_id: e for e in CampaignLead.objects.for_org(org).filter(campaign=campaign)}
    old = leads[len(leads) // 2 :]
    count, day, called = CALLS[ctx.business], 9 * 3600, []
    for i in range(count):
        lead = old[i % len(old)]
        rep = lead.owner
        # From five weeks ago to today; busier lately.
        back = int(25 * day * (1 - (i + 1) / count) ** 1.6) + 900
        at = calendar.before(now, back)
        outcome = pick(rng, OUTCOMES) if lead.stage not in ("converted", "lost") else Outcome.NO_ANSWER
        if i % 13 == 6 and lead.stage not in ("converted", "lost"):
            outcome = Outcome.CONVERTED
        talk = 0 if outcome in UNREACHED else rng.randint(40, 540)
        answered = at + timedelta(seconds=4)
        call = Call.objects.for_org(org).create(
            provider="simulated",
            provider_ref=new_ref(),
            direction=Direction.OUTGOING,
            status="ended",
            result=UNREACHED.get(outcome, Result.ANSWERED),
            number=lead.phone,
            caller_name=lead.name,
            team=sales,
            agent=rep,
            created_at=at,
            answered_at=answered if talk else None,
            ended_at=min(answered + timedelta(seconds=talk), now),
            talk_seconds=talk,
            wrapped_up_at=min(answered + timedelta(seconds=talk + 20), now),
            transcript=transcripts.sample("Sales", talk, i) if talk else [],
        )
        Attempt.objects.for_org(org).create(
            call=call, lead=lead, campaign=campaign, rep=rep, outcome=outcome, created_at=at
        )
        stage = services.next_stage(lead.stage, rules[outcome][0])
        if stage != lead.stage:
            lead.stage = stage
            lead.save()
        entry = entries[lead.pk]
        entry.attempts += 1
        entry.status = "done"
        entry.save()
        called.append(lead)
    return called


def _follow_ups(ctx, now, campaign, called, leads) -> None:
    """Some finished, on time and late; for the rep some overdue and some due today."""
    rows, rep = FollowUp.objects.for_org(ctx.org), ctx.users["sales_rep"]
    for i, lead in enumerate(dict.fromkeys(called)):
        if i >= 14:
            break
        due = now - timedelta(days=1 + i, hours=i % 5)
        late = timedelta(hours=5) if i % 4 == 3 else timedelta(minutes=6)
        rows.create(
            lead=lead,
            rep=lead.owner,
            campaign=campaign,
            due_at=due,
            status="done",
            done_at=due + late,
            reminded=True,
        )
    mine = [
        lead
        for lead in leads
        if lead.owner == rep and lead.consent_source and lead.stage not in ("converted", "lost")
    ]
    plan = [
        (-timedelta(hours=26), 1, "Asked for the price list"),
        (-timedelta(hours=2), 2, "Was driving"),
        (-timedelta(minutes=25), 1, "Wants to talk to her partner first"),
        (timedelta(minutes=40), 2, "Free after lunch"),
        (timedelta(hours=2), 1, "Ready to decide"),
        (timedelta(hours=3), 3, "Only if there is an offer"),
        (timedelta(days=1), 2, "Back from travel"),
    ]
    zone = calendar_for(ctx.org).zone
    midnight = now.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    for i, (delta, priority, note) in enumerate(plan):
        due = now + delta
        if timedelta(0) < delta < timedelta(days=1):
            due = min(due, midnight - timedelta(minutes=2 * (6 - i)))  # still today, however late it is
        lead = mine[(3 + 2 * i) % len(mine)]
        rows.create(
            lead=lead,
            rep=rep,
            campaign=campaign,
            due_at=due,
            priority=priority,
            note=note,
            reminded=delta < timedelta(0),
        )
        if lead.stage == "new":
            lead.stage = "follow_up"
            lead.save()


def count(org) -> int:
    return Lead.objects.for_org(org).count()
