# Ticket targets (SLA)

Every ticket has two targets: the **first answer** and the **solution**. Both depend on the priority and count business time from the moment the ticket is created.

| Priority | First answer | Solution |
| --- | --- | --- |
| Urgent | 30 minutes | 4 hours |
| High | 1 hour | 8 hours |
| Normal | 4 hours | 24 hours |
| Low | 8 hours | 45 hours |

These are the defaults, in business hours: with a nine-hour day, 24 hours are a little under three working days. An admin changes them under Desk settings.

## What counts

- Only opening hours count. Default: Monday to Friday, 9 to 6, in the business's time zone. Holidays are closed days.
- The clock stops while the status is **Pending customer**, and runs again when the customer writes or someone changes the status.
- **On hold** does not stop it: the wait is ours, not the customer's.
- An internal note is not an answer. The first message to the customer is.
- After reopening a solved ticket, the time it was solved does not count.
- A deadline that was missed stays missed, even if the ticket is paused later.

## States

| State | When |
| --- | --- |
| Fine | 20 percent of the target or more is left |
| Breaching soon | Less than 20 percent is left |
| Breached | The target is used up and the work is not done |
| Met | Done in time |
| Paused | Waiting for the customer |

## Examples

Open Monday to Friday, 9 to 6; normal priority (4 hours, 24 hours).

| What happens | Result |
| --- | --- |
| Created Monday 10:00 | First answer due Monday 14:00, solution due Wednesday 16:00 |
| Same ticket, Monday 13:13 | Breaching soon: 47 minutes left, under 48 |
| Same ticket, no answer by Monday 14:01 | Breached |
| Two business hours from Friday 17:00 | Monday 10:00 |
| Two business hours from Monday 17:00, Tuesday is a holiday | Wednesday 10:00 |
| Created Monday 10:00, pending from Monday 11:00 to Tuesday 11:00 | Nine business hours are left out: solution due Thursday 16:00 |

`backend/tests/test_sla.py` checks each of these.

## Warnings

The tick (`POST /api/internal/tick`, every 5 minutes in production, `docs/DEPLOY.md`) looks at every open ticket:

- **Breaching soon**: a warning to the assignee, or to the supervisors when nobody has the ticket.
- **Breached**: an escalation to the supervisors, or to the admins when there is no supervisor. It ignores quiet hours.

Each goes out once per target, as a bell notification, a live toast and an email, with a line in the audit log. If the deadline moves away, for example because the priority was lowered, the next approach is warned about again. A warning can be up to one tick (5 minutes) late, and a short target can go straight to an escalation.

On your PC nothing calls the tick. To do it by hand, in `cmd.exe` from `backend` with the environment active:

```
python manage.py shell -c "from core.tasks import run_tick; print(run_tick())"
```

## Changing the rules

New hours, holidays or targets apply to every open ticket at once. Solved tickets keep the result they had.

"Targets kept today" on the supervisor's home counts targets decided today: answered or solved today, or missed today. Merged tickets are left out.

The arithmetic is in `backend/teams/calendar.py` and `backend/tickets/sla.py`.
