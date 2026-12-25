# Three-minute demo video

One story from start to finish: a customer looks for help and then writes, Desk AI triages it, a call comes in and is answered with help, the supervisor watches and reviews it, a sales rep works the dialer, and the admin switches the AI off to show it still works.

Say this once, at the start, and keep it on screen in the caption: **every business, person and number is invented; telephony is simulated (no call reaches a phone line); the AI features use a fake provider by default, so no text leaves the server.**

## Before recording

1. Run the app (README) and reset the demo so the numbers look fresh: `python manage.py seed_demo --reset`.
2. Open four browser windows (normal and private ones, so each keeps its own sign-in) at 1280 × 800:
   - **A**: `http://localhost:5173/help` (the customer).
   - **B**: `http://localhost:5173/login`, **Continue as Support agent**.
   - **C**: **Continue as Supervisor**.
   - **D**: **Continue as Sales rep**.
3. In **B**, set **My state** (top bar) to **Available**.
4. Zoom every browser to 100 %, close notifications, and keep the mouse still while you talk.

## Script

| Time | Window | Say | Click |
| --- | --- | --- | --- |
| 0:00 | A | "ConnectDesk is a support and sales-calling desk for small businesses. The business here is invented, calls are simulated and the AI is a built-in fake by default." | – |
| 0:10 | A | "A customer first looks in the public help centre." | Type `router red light` in **Search the help centre**. Open **Router lights and what they mean**. |
| 0:20 | A | "It doesn't solve it, so she writes to the business." | Open `/widget` (the chat box on the business's website): **Your name** `Neha`, **Email** `neha@mailbox.example`, **How can we help?** `My router light is red and the internet stopped this morning.` → **Start chat**. |
| 0:32 | B | "The agent sees it at once in the shared inbox. Smart triage already suggests a category, priority, team and tags, with how sure it is and why." | **Inbox** → Neha's conversation. Point at **Smart triage**, then **Confirm selected**. |
| 0:45 | B | "Desk AI shows who she is, her mood, the most relevant help articles, and replies that cite them. AI suggests, humans decide: Insert only fills the answer box." | In **Desk AI**: point at **Relevant articles**, switch the tone to **Short**, **Insert** the first reply, edit one word, **Send answer**. |
| 1:02 | B | "If it needs follow-up it becomes a ticket, with first-answer and solution targets that count business hours only." | **Create ticket** → **Create ticket** in the form → point at the first-answer and solution targets. |
| 1:12 | C | "Now a phone call. The supervisor simulates a caller who presses 2 for Support." | **Wallboard** → **Simulate incoming call** → **Keys pressed in the menu**: the Support choice → **Start the call**. |
| 1:20 | B | "The agent's softphone rings with who is calling. During the call, Desk AI keeps a running summary from the sample transcript and reads the caller's mood." | **Phone** panel → **Accept**. Talk over the wait (about 15 s) until **Running summary** fills. |
| 1:40 | C | "The supervisor sees it live: calls waiting, longest wait, service level, and who is talking." | Point at the agent's **Talking** state on the wallboard. |
| 1:47 | B | "At the end Desk AI suggests the disposition and a wrap-up note. The agent can use it and change it." | **End call** → **Use suggestion** → add a word to the note → **Save and finish**. |
| 1:58 | C | "Quality: Desk AI pre-scores the call on the scorecard and quotes the agent. Only the supervisor can finalise the score." | **Quality** → **Pre-score** the call under **Not reviewed yet** → change one score → **Finalise** → **Finalise**. |
| 2:15 | C | "Insights show new conversations per day, today's spike and what an article could answer." | **Insights**: point at "Spike: … up 7x today" and the week-against-week table. |
| 2:25 | D | "A sales rep works through leads. Each has a score from 0 to 100 with its reasons." | **Leads** → **Order**: **Highest lead score first** → open the first lead, point at **Lead score**. |
| 2:35 | D | "The power dialer calls them one after another. It never dials a number on the do-not-call list, without recorded consent, or outside the lead's calling hours." | **Sales calling** → **Start calling**. Wait for the call, **End call** → **Interested** → **Save outcome**. |
| 2:48 | D | "After the call it lists the objections it heard with the team's answers, and drafts a follow-up. Nothing is sent." | Point at **Coaching for this call**. |
| 2:53 | – | "Everything also works with AI switched off, and the code, tests and evaluation results are on the For recruiters page." | Show `/for-recruiters`, **Engineering quality**. |
| 3:00 | – | End. | – |

## Optional: show it works without AI (add 15 seconds)

Sign in as **Admin** → **Desk AI settings** → **Where suggestions come from**: **No AI: rules only** → **Save settings**. Open the same ticket again: the panel still shows a summary, mood, articles and replies, now marked as made by rules. Switch it back afterwards.

## Notes

- If a step is slow (the free server can sleep), cut it in editing rather than speeding up the video.
- Never show a real email address or phone number. The demo's numbers are invented (`+91 90000 …`).
- Record at 1280 × 800 so the text stays readable on a phone.
