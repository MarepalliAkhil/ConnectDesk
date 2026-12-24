"""Every 15 minutes: warn before a deadline, escalate after it."""

from django.db.models import Q

BATCH = 200


def tick(now) -> dict:
    from orgs.models import Organisation

    from .models import DONE, Ticket
    from .services import alert

    owed = Q(first_responded_at=None) & (
        Q(first_warned=False, first_soon_at__lt=now) | Q(first_escalated=False, first_due_at__lt=now)
    )
    owed |= Q(resolution_warned=False, resolution_soon_at__lt=now)
    owed |= Q(resolution_escalated=False, resolution_due_at__lt=now)
    # Every organisation's: the cron job works for all of them (tests/test_org_scoping.py lists this file).
    due = list(
        Ticket.everything.exclude(status__in=DONE)
        .filter(owed)
        .order_by("resolution_due_at")
        .values_list("pk", "org")[:BATCH]
    )
    orgs = Organisation.objects.in_bulk({org for _, org in due}) if due else {}
    warnings = escalations = 0
    for pk, org in due:
        warned, escalated = alert(pk, orgs[org], now)
        warnings += warned
        escalations += escalated
    return {"sla_warnings": warnings, "sla_escalations": escalations}
