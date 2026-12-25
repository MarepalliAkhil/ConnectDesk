# Progress

## Day 1: the core

From LaunchPad: accounts, organisations, permissions, audit log, email, notifications, files, the assistant, demo tools and the glass design.

## Day 2: contacts, inbox and tickets

- Roles: admin, supervisor, agent, sales rep, viewer. A migration renames the starter's roles in an existing database (owner to admin, manager to supervisor, member to agent).
- Contacts and companies: encrypted email and phone, search, duplicates, merging, history.
- Inbox: email, web chat, form and phone in one list, with filters, search and saved views; live chat; internal notes; canned responses; call log.
- Tickets: numbers, teams, assignment in turn, business-hours targets, warnings and escalations, merging, satisfaction survey.
- Home pages for agents and supervisors; desk settings for admins.
- Public pages: landing page, contact form, chat widget, survey.
- Demo: two businesses, 10 accounts, 40 contacts, 60 conversations, 45 tickets.

## Day 3: call centre and sales calling, simulated

- Admins, also in the demo, change teams, hours, holidays, targets and assignment. Supervisors look.
- Telephony behind an adapter with one simulated provider.
- Phone menu editor, queues with priority, overflow and callbacks, agent states, softphone with hold and transfers, wrap-up with disposition and ticket, callback list with timers, live wallboard, call simulator.
- Leads with CSV import, campaigns, power dialer, outcome rules, follow-ups with reminders, do-not-call list, calling hours by time zone, masked numbers, performance.
- Home pages show calls, follow-ups, the wallboard summary and the sales leaderboard.
- Demo: 200 past calls, 2 campaigns, 120 leads, follow-ups due and overdue, a do-not-call list.

## Day 4: Desk AI

- Golden rules: AI suggests, humans decide; nothing is sent, changed, closed or dialled without a confirmed card; personal data is removed before any text reaches a model; internal notes never reach a suggestion.
- Knowledge base with articles (draft or published, internal or public), keyword search with ranking, a public help centre, and draft articles from solved tickets.
- Agent assist on tickets and chats: customer summary, mood and escalation risk, replies in three tones that cite articles, next best actions as cards.
- Call assist: a running summary of the simulated transcript, a suggested disposition and wrap-up note.
- Smart triage with confidence and reasons, a triage queue, duplicate detection and merge cards; optional auto-apply for category and tags only.
- Quality: a configurable scorecard, AI pre-scores with evidence, supervisor review and finalising, agents' own scores, a dashboard.
- Sales coaching: lead scores with reasons, the dialer ordered by score, objections with an editable playbook, follow-up drafts.
- Insights: contact reasons, spikes, deflection, acceptance rate per feature, AI cost per day.
- Saved views in the inbox: private, pinned, shared with a team by supervisors.
- Admin page for Desk AI; evaluation sets measured in both rule and fake-provider mode (`docs/AI_EVALS.md`).
- Demo: 25 articles per business, triage history, scored calls, lead scores, a playbook, a spike, AI usage history.

### Day 4, completed later

- The assist panel lists the most relevant help articles, with how well each matches.
- Insights show new conversations per day and each contact reason against the week before.
- Tickets are named as tickets in Quality (CD-000123 · subject), and their review links to the ticket.
- Saved views can be renamed and given the current filters; changes are audited, names stay unique per person.

## Day 5: recruiter polish and deployment readiness

- For recruiters page: overview with the story of one call, features with screenshots, architecture, Desk AI golden rules, engineering quality, honest limits, one-click demo per role, about me and contact.
- `scripts/quality_report.py` writes the test counts and evaluation results the page shows (`shared/quality.json`); `scripts/screenshots.py` makes the screenshots; `scripts/route_check.py` opens every page as every role and reports console errors, axe faults and sideways scrolling.
- `python manage.py deploy_check`: settings, environment values, the database and whether the keys still read the stored data, without printing secrets.
- The demo seed writes in bulk, about 3,000 queries in all, and prints progress per part, so the first seed over Neon is quick.
- Visitors no longer ask the server who is signed in (no 401 in their console); the signed-in frame and the animation engine load only when needed, which makes the public pages lighter.
- `docs/DEPLOY.md` rewritten step by step; `docs/career/` with a demo script, a post draft and interview notes.

### Day 5, completed later

- For recruiters page: a note at the top that telephony and the AI defaults are simulated, the support and sales flows step by step, the five roles, and the tech stack.
- `docs/screenshots/`: 14 screens from demo data with a README, made by `scripts/screenshots.py`.
- A three-minute demo script; interview notes with plain-language explanations and the known limits.

## Next

- A real telephony provider, if the product ever needs one.
- Assistant tools for contacts and tickets.
- Embeddings for the knowledge base (pgvector), and languages other than English for Desk AI.
- Run the Desk AI evaluations with a real provider.
- An adapter for real incoming email.
