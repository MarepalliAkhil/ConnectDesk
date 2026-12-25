# Sales calling

Leads, campaigns and a power dialer. The calls are simulated (`docs/TELEPHONY.md`).

## Leads

A lead has a stage: new, contacted, interested, follow-up, converted or lost. A converted lead becomes a contact, or is linked to the contact with the same number or email.

Sales reps see the leads they own and those in their share of a campaign. Admins, supervisors and viewers see all. A lead added by a rep belongs to that rep.

**CSV import** (admins and supervisors): choose a file, match the columns, look at the result, import. Rows with a problem and duplicates are listed with their row number and left out. A duplicate has the phone or email of another lead, of a contact, or of an earlier row. At most 2,000 rows at a time.

## Campaigns

A campaign has leads, reps, calling hours (09:00 to 21:00 unless changed) and a script. Leads stay with their owner if the owner is in the campaign; the others are shared out evenly. If a rep leaves, their waiting leads go to the others.

Script placeholders: `{lead.first_name}`, `{lead.name}`, `{lead.company}`, `{agent.first_name}`, `{business.name}`.

## The dialer

"Start calling" calls the next lead. After the call the rep saves an outcome; when the wrap-up time ends, the next lead is called. "Next lead now" does not wait. Pause, resume and stop work at any time. Calls nobody answers save their outcome themselves and are tried again later.

| Outcome | New stage | Tried again |
| --- | --- | --- |
| Connected | Contacted, never backwards | No |
| Interested | Interested | No |
| Callback requested | Follow-up, with a planned call | At the agreed time |
| Converted | Converted | No |
| Not interested, wrong number | Lost | No |
| No answer, busy, switched off | No change | Yes, up to a limit |

Admins and supervisors change these rules under Sales settings.

## Who is not called

The server checks before every call, from the dialer, a lead or a follow-up. The reason is shown and written to the audit log.

| Reason | What happens |
| --- | --- |
| On the do-not-call list | Skipped for good. Also refused on the keypad and on contacts |
| No consent recorded | Skipped for good |
| Already converted or lost, or no phone number | Skipped for good |
| Outside calling hours in the lead's time zone | Waits until the hours begin |

These are the rules of this app, not legal advice. It does not check any official do-not-call register: import such a list yourself.

## Follow-ups

A planned call has a time, a priority and a note. The Today list shows what is due before midnight, by time and then priority, with overdue calls marked. The rep is reminded once, by bell, toast and email, up to 15 minutes ahead. Moving a call allows one more reminder. The reminder needs the scheduled job (every 5 minutes, `docs/DEPLOY.md`).

A follow-up counts as on time when it is done within 30 minutes of its time.

## Performance

Per day (14 days) and per week (8 weeks): calls made, share connected, talk time, follow-ups on time and conversions. The conversion rate is conversions per connected call. A rep gets only their own numbers, whatever they ask the API for.
