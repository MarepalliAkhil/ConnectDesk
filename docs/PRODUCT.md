# ConnectDesk

Every customer conversation, in one desk. ConnectDesk is a customer support and sales calling platform for small and mid-size businesses. Each business is one organisation and sees only its own data.

Everything in the demo is fictional. Calls are simulated: the app never dials (`docs/TELEPHONY.md`). Incoming email is simulated too.

## Roles

| Role | Sees | May |
| --- | --- | --- |
| `admin` | Every team | Everything in the business: people, teams, hours, targets, canned responses, the phone menu and queues, logs |
| `supervisor` | Every team | Work on any ticket, merge contacts and tickets, read the desk and call settings, watch the wallboard, simulate calls, manage campaigns, sales rules and the do-not-call list |
| `agent` (Support agent) | Their own teams, and what is assigned to them | Answer, write notes, open, change and merge tickets, take and make calls, simulate an email |
| `sales_rep` | The same | The same, except merging tickets and simulating an email. Also calls leads. Sees only the last four digits of phone numbers, and only their own leads, follow-ups and performance |
| `viewer` | Every team | Nothing: reading only |

`shared/policy.json` decides. `actions` say what a role may do; `scopes` say how much it sees (`desk.all_teams`, `phones.full`, `sales.all_reps`). To let agents see every team, add `agent` to that scope.

Customers have no account. They use the public pages.

## Modules

| Module | What it holds |
| --- | --- |
| `teams` | Teams, their people, who is away, whose turn it is, business hours and holidays |
| `contacts` | Contacts, companies, duplicates, merging, the history of a customer |
| `inbox` | Conversations, messages, internal notes, call log, canned responses, the public form and chat |
| `tickets` | Tickets, the SLA clock (`docs/SLA.md`), surveys, the home page, the desk settings |
| `calls` | The simulated call centre: phone menu, queues, agent states, softphone, callbacks, wallboard, do-not-call list (`docs/TELEPHONY.md`) |
| `sales` | Leads, campaigns, the power dialer, outcomes, follow-ups, performance (`docs/SALES.md`) |
| `kb` | Help articles, their search index, the public help centre |
| `deskai` | Desk AI: assist, triage, quality, sales coaching, insights, its settings (`docs/AI.md`) |

The rules are in each module's `services.py`. LaunchPad's example module, `notes`, is switched off in `shared/product.json`. Its code stays because the starter's own tests use it as their example record.

## How things work

**Conversations and tickets.** Email, chat and calls make a conversation; the contact form makes a conversation with a ticket. Any conversation can become a ticket. From then on the ticket decides the status, priority, team and assignee, and the conversation follows.

**Email.** Answers go out through LaunchPad's email outbox. Each subject ends with a reference, `[ref:…]`. An email with that reference, from the same address, continues the conversation; from any other address it starts a new one. LaunchPad has no inbound mail adapter, so "Simulate an email" in the inbox (`POST /api/inbox/receive-email`) stands in for one.

**Chat.** `/widget?desk=<key>` is made for a frame on the business's website; the code to paste is under Desk settings. The visitor's browser keeps a secret that opens only their chat. Answers arrive over the same WebSocket as notifications.

**Unchecked addresses.** Visitors of the form and the chat type their own email address, and nobody verifies it. The app says so beside the conversation. When a chat is merged into another ticket, the visitor's window ends and never shows the other messages.

**Internal notes.** `inbox.services.customer_messages` is the only list a customer can read, and it leaves notes out. Emails contain only the text that was sent.

**Assignment.** Each team assigns by hand or in turn. In turn means: the available person who has waited longest. People marked away are skipped.

**Canned responses.** Placeholders: `{contact.first_name}`, `{contact.name}`, `{ticket.number}`, `{ticket.subject}`, `{agent.first_name}`, `{business.name}`. They are filled in once, as plain text.

**Desk AI.** Suggestions only: AI suggests, humans decide. Nothing is sent, changed, closed or dialled until a person confirms a card, and personal data is removed before any text reaches a model. Admins choose the features, the provider (or rules only) and the thresholds under Desk AI settings. Who may do what is in `shared/policy.json` (`deskai.*`, `triage.*`, `qa.*`, `coaching.*`, `kb.*`, `insights.read`). Details: `docs/AI.md`.

**Knowledge base.** Admins and supervisors write articles; everybody signed in reads them. Only published public articles appear in the help centre and in suggested replies.

**Saved views.** Anyone may save a set of inbox filters under a name, pin it, rename it, give it the filters shown now, or delete it; changes and deletions are in the audit log. Supervisors and admins may share one of their views with a team; the team sees it but cannot change it.

**Survey.** Resolving a ticket emails a link for one rating (1 to 5) and a comment. It works once, for seven days. A customer who answered is not asked again for the same ticket.

**Phone numbers.** Sales reps see `•••••• 1234` everywhere. During their own call they can show the whole number; each time is written to the audit log.

**Personal data.** The email and phone of contacts and leads are encrypted, with a blind index for exact search. The email log keeps the address an email went to in clear text for 30 days, as LaunchPad does.

## Public pages

| Page | For | Limit per visitor address |
| --- | --- | --- |
| `/contact?desk=<key>` | Writing to the business | 5 an hour |
| `/widget?desk=<key>` | Chatting | 10 new chats an hour, 20 messages a minute |
| `/survey?token=…` | Rating a solved ticket | 30 an hour |
| `/help?desk=<key>` | Reading and searching help articles | 120 a minute |
| `/for-recruiters` | What the project is, how it is built and tested, and the demo buttons | - |

Without `desk`, a page belongs to the first demo business in demo mode, or to the only business there is.

## Not there yet

- Real phone calls. Only the simulated provider exists.
- Receiving real email.
- The assistant has no tools for contacts or tickets yet; it points to pages.
- Desk AI searches by keywords, not meaning, and works in English only.
