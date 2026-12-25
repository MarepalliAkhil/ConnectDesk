# Telephony

Every call in ConnectDesk is simulated. Nothing dials a number, no phone rings outside the browser, nobody speaks and nothing is recorded. Menus, queues, routing, states, timers and records are real code; only the voice is missing.

## The parts

| File | What it does |
| --- | --- |
| `calls/engine.py` | Decides everything: menus, queues, who gets a call, states, transfers |
| `calls/providers/base.py` | `TelephonyProvider`, the adapter interface |
| `calls/providers/simulated.py` | The only provider there is |
| `calls/ivr.py` | Checks the phone menu |
| `calls/records.py` | The line in the inbox and the wrap-up |
| `calls/wallboard.py` | The supervisor's numbers |
| `calls/scheduled.py` | The scheduled job (every 5 minutes): late callbacks, demo calls |

## How a call goes

1. It arrives at the phone menu. After 30 seconds without a key, it goes to the default team. Outside business hours it goes to voicemail or to the callback list, as set under Call settings.
2. It waits in the queue of a team. Queues with priority 1 are answered first, then the longest wait.
3. It rings at the available member of the team who has been free the longest. If they do not answer, it goes on to the next person and they are set to a break.
4. After the longest wait it moves to the overflow team, once. With no such team, or after a second long wait, it becomes a callback.
5. When it ends, the agent has the wrap-up time for a disposition, notes and a ticket. The call is in the inbox and in the history of the contact.

Callers who give up, are not answered, leave a voicemail or ask for it are put on the callback list. The same number waits there once per team. Its timer counts business minutes. Talking to the person closes it, and supervisors hear once about a late one.

## Agent states

Available, on a call, wrap-up, on a break, offline. People choose available, break or offline; the rest follows their calls. Every change is kept with its length. Whoever closes the app is offline after five minutes; if they were on a call, it ends after ten.

Break and offline also mean "away" for tickets that are assigned in turn.

## No background process

There is no worker. Each time somebody's phone or the wallboard asks (every few seconds) and on every run of the scheduled job, the engine locks the settings row of the business and applies everything that was due since the last look, in order and at the time it was due. So a caller who gave up at 10:03 is recorded at 10:03, even if the next look is at 10:10. The lock is also why one call never reaches two people.

The cost: if nobody has the app open, nothing happens on the screen until the next look.

## Simulating calls

Supervisors and admins choose "Simulate incoming call" on the wallboard, then the caller and the keys. They can also play the caller: press keys, ask for a callback, hang up. "Treat the desk as open" lets you try it in the evening.

Demo mode (Call settings) lets the scheduled job keep up to three invented calls going during business hours. The job is `POST /api/internal/tick`; `docs/DEPLOY.md` says how to schedule it. On your PC nothing runs it by itself.

Dialled calls are answered about six times in ten. The others are not answered, busy or switched off.

## Adding a real provider

This has not been done or tested. The interface was written for it:

1. Write a class with the methods of `TelephonyProvider`: `place_call`, `connect`, `hang_up`, `hold`, `mute`, `say`. Each calls the provider's API. `place_call` stores the provider's own id in `call.provider_ref`. `due_events` returns an empty list.
2. Add a webhook endpoint that checks the provider's signature and turns each message into a `ProviderEvent` (`INCOMING`, `DIGIT`, `ANSWERED`, `FAILED`, `HUNG_UP`) for `engine.handle_event`. Give it an action in `shared/policy.json`.
3. Add the class to `PROVIDERS` in `calls/providers/__init__.py`, and its name to the check in `config/settings.py`.

It would also need work that does not exist here: sound in the browser (WebRTC), reading menus aloud, a background worker instead of catching up on requests, real transcripts with consent to record, provider costs and limits, and the telephone rules of the country, such as registration of commercial callers in India.

## Limits

- No voice, no recording. Transcripts are invented lines, labelled "Sample transcript".
- A transfer goes to one person or team; there are no conferences.
- The menu has at most 20 menus of 10 keys, in one language.
- The figures on the wallboard describe simulated calls.
