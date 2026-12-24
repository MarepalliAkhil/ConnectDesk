"""Every 15 minutes: remind reps of follow-ups that are due by the next look."""

from datetime import timedelta

AHEAD = timedelta(minutes=15)


def tick(now) -> dict:
    from django.db import transaction

    from notifications.services import notify

    from .models import FollowUp

    # Every organisation's, as cron jobs do (tests/test_org_scoping.py lists this file).
    due = FollowUp.everything.filter(status="open", reminded=False, due_at__lte=now + AHEAD)
    sent = 0
    for pk in list(due.values_list("pk", flat=True)[:200]):
        with transaction.atomic():
            rows = FollowUp.everything.select_for_update(skip_locked=True, of=("self",))
            row = (
                rows.select_related("rep", "lead", "org").filter(pk=pk, status="open", reminded=False).first()
            )
            if row is None:
                continue
            late = row.due_at < now
            notify(
                row.rep,
                org=row.org,
                kind="follow_up_due",
                title=f"{'Overdue: call' if late else 'Call'} {row.lead.name}",
                body=row.note or "You planned this follow-up.",
                link="/calling",
            )
            row.reminded = True
            row.save(update_fields=["reminded"])
            sent += 1
    return {"follow_up_reminders": sent}
