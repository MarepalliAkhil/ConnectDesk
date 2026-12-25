# Interview notes

Ten questions an interviewer is likely to ask about ConnectDesk, with short answers that match the code. File names are there so you can open the code during a call. Numbers that change (test counts, evaluation results) are in `shared/quality.json` and on the For recruiters page; quote them from there.

## In simple words

Use these when someone asks "what is it?" before going into detail.

- **What it is.** A help desk and a calling tool for a small business. Customers write or call; the team answers in one place; sales staff call people who asked to be called.
- **The inbox.** Email, website chat, the contact form and calls all arrive in one list, so nobody has to check four places.
- **A ticket.** A problem someone has to solve, with a deadline. The deadline only counts working hours, so a message on Friday evening is not "late" on Saturday.
- **The call centre.** A phone menu ("press 2 for Support"), a queue, and a phone inside the browser. It is simulated: it behaves like a real phone line but never dials anyone.
- **The dialer.** Calls a list of interested people one after another, and refuses to call anyone who said no, never gave permission, or is outside calling hours where they live.
- **Desk AI.** A helper that suggests replies, sorting, quality scores and sales tips. It only suggests: a person reads, edits and decides. By default it uses a built-in fake, so nothing is sent to an AI company.
- **Roles.** Admin (settings), Supervisor (watches and reviews), Support agent (answers), Sales rep (calls leads), Viewer (reads only). One file decides who may do what, and everything not listed is refused.

## Likely questions

### 1. Walk me through the architecture.

Three free services. The pages are a React 18, TypeScript and Vite app on Vercel. Vercel forwards `/api/*` to one Django 5.2 service on Render, which serves both HTTP (Django REST framework) and WebSockets (Channels) from a single Daphne process. PostgreSQL is on Neon. A scheduler (cron-job.org) calls `/api/internal/tick` every 5 minutes and `/nightly` once a day, so there is no background worker to pay for.

The browser keeps no token: sign-in sets HttpOnly cookies (a 15-minute access token and a 7-day refresh token that rotates), and writes need a CSRF header. WebSockets cannot go through Vercel, so the page asks for a single-use ticket (`POST /api/realtime/ticket`, valid 30 seconds) and connects straight to Render with it (`notifications/consumers.py`).

### 2. How do you keep one business from seeing another's data?

Every business table inherits `OrgModel` (`orgs/scoping.py`). Its default manager raises `UnscopedQuery` unless the query says `.for_org(org)`, so forgetting the filter fails loudly in tests instead of leaking quietly. On top of that, `shared/policy.json` lists who may call each endpoint and is deny-by-default; `tests/test_policy.py` has a matrix that calls every endpoint as every role and checks both the allowed and the refused answers, and fails if a new endpoint is missing from it.

### 3. How does the SLA clock count business hours?

`teams/calendar.py` is pure arithmetic with no database. For each local date it knows the opening window (or none for closed days and holidays), converts it to UTC through `zoneinfo`, and adds up the overlap with the interval. `after(start, seconds)` walks forward day by day until that many open seconds have passed. `tickets/sla.py` recomputes a ticket's clock from its creation time minus the periods it was "Pending customer", so changing hours, holidays or targets gives the right answer for every open ticket. The deadlines are also stored on the ticket so lists and the tick can filter in SQL. `docs/SLA.md` has worked examples (Friday 17:00 plus two business hours is Monday 10:00), and `tests/test_sla.py` checks each one, including daylight-saving days.

### 4. Without a background worker, how do calls time out, ring and give up on time?

The engine catches up. Every request that touches the phone, and every tick, opens the engine with `select_for_update` on the business's call settings row (`calls/engine.py`, `open_engine`). Inside that lock it replays everything that fell due since the last look, in order and at the time it was due (a caller who gave up at 10:03 is recorded at 10:03 even if the next look is at 10:10). The same lock is why one call can never be given to two people.

### 5. How is a call routed?

`Engine.route`: waiting calls are sorted by queue priority, then by how long they have waited; each goes to the member of that team who has been available the longest, is not busy and has not already declined that call. If the person does not answer, they are put on a break (so the call does not come back to an empty chair) and the call goes back to the front of the queue; after the queue's longest wait it overflows to another team once, and otherwise ends and goes on the callback list. A caller may also ask for a callback after the queue's waiting time. The phone menu editor refuses loops and keys without a target, so a caller cannot get stuck.

### 6. What stops the dialer from calling someone it should not?

One function, `sales/compliance.py` `refusal()`, asked before every sales call whichever button started it. It refuses when there is no number, when the number is on the do-not-call list, when no consent was recorded, when the lead is already converted or lost, and outside the calling window in the lead's own time zone (it also says when the window opens again). The dialer skips refused leads with the reason shown to the rep and written to the audit log. Sales reps only ever see the last four digits of a number; showing it in full during their own call is audited too.

### 7. How do you make sure the AI never acts on its own?

The model has no tools that change data. Every Desk AI action (tell a supervisor, move to a team, send an article, offer a callback, merge, draft an article) is a proposal card created by the server from its own list of next steps, not from the model's text (`deskai/actions.py`). Confirming a card checks the policy and the person's permissions again, runs it once, and it expires otherwise. The only exception is opt-in: an admin may let triage set the category and tags of a new conversation above a confidence threshold, never the priority, team or status, and each time is audited.

### 8. What guardrails are there around the model's input and output?

Input: the customer's text is cleaned and wrapped in a data block with a random tag it cannot fake; emails, phone, card, ID and bank numbers are replaced (`[email]`, `[phone]`, `[card number]`); the customer's name becomes `[customer]`; internal notes and internal articles are never sent. Output: JSON only, then checks: categories, priorities and article ids must come from the lists given; every number must appear in the sources; quotes must really be in the transcript (QA evidence must be the agent's words); a reply that promises a refund, a discount or a date must cite an article that says so. Anything that fails falls back to the rules. Around it: per-organisation and platform budgets, a daily call cap, a circuit breaker after repeated failures, an hour of caching, and a usage log that keeps counts and cost, never text.

### 9. How did you evaluate it, and what do the numbers mean?

`python manage.py run_ai_evals` runs fixed sets (40 suggested replies, 40 triage, 20 sentiment, 20 QA, 20 sales calls, 10 prompt-injection attempts) in two modes, rules only and the fake provider, inside a transaction that is rolled back, and writes `docs/AI_EVALS.md` and `docs/AI_EVALS.json`. Be honest about the limits: the fake provider applies the same rules to the redacted text and obeys any injected instruction, so the fake column measures the pipeline and the guards (redaction, parsing, validation, refusing an obedient model), not a model's judgement; and I wrote the expected answers alongside the rules. The injection set is the strongest result: an obedient model asking for a refund or full QA marks never produced an action, a promise or a changed record. The next step would be running the same sets against a real provider.

### 10. What would you change for real customers?

- A real telephony provider behind the existing adapter (`calls/providers`), and an inbound email adapter instead of the simulation.
- Redis for the channel layer and the cache once there is more than one server process (today the Dockerfile starts exactly one, which is why the in-memory layer is safe).
- Embeddings (pgvector) for article search instead of keyword search, and languages other than English.
- A real model behind the AI adapter, evaluated with the same sets before switching it on, plus a consent screen per person.
- Encryption key rotation: the ciphertext already carries a `v1:` prefix to make room for it (`core/crypto.py`); never change the keys in place.

## Known limits

Say these before the interviewer finds them.

- **Telephony is simulated.** No call reaches a phone line; transcripts are invented samples, and the pages say so. A real provider would plug in behind the same adapter.
- **Incoming email is simulated.** A form stands in for a mail server. Outgoing email goes to the console unless a provider is configured.
- **The AI is a fake by default.** It applies the rules to the cleaned text and obeys any instruction, so the evaluation numbers test the guardrails and the pipeline, not a real model's judgement. A real provider has not been evaluated yet.
- **I wrote the evaluation sets myself**, next to the rules, so they show the rules work on those examples, not on real customers.
- **Search is keyword search**, not meaning-based, and Desk AI works in English only.
- **One server process.** Live updates and sign-in tickets live in that process's memory; more servers would need Redis.
- **Free hosting sleeps** when nobody uses it, so the first visitor after a quiet spell waits up to a minute.
- **Not used by real customers.** All demo data is invented, and there has been no load testing.
