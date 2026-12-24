# ConnectDesk

Every customer conversation, in one desk: a customer support and sales calling platform for small and mid-size businesses. Email, web chat, contact forms and calls arrive in one inbox; tickets have targets that run in business hours; every customer has one history. The businesses and customers in the demo are fictional, and every phone call is simulated: nothing here dials a number.

Django 5.2, PostgreSQL, React 18, Vite, TypeScript and Tailwind. Accounts, organisations, permissions, the audit log, email, notifications and the assistant come ready made.

## Run it on your PC

Needs Python 3.12 (`winget install -e --id Python.Python.3.12`), Node 22 and Docker Desktop. In `cmd.exe`, from this folder:

```
docker compose up -d
cd backend
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

In a second window, from the same folder:

```
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173, choose a demo business and a role on the sign-in page. To see the customer side, open http://localhost:5173/widget (chat) or http://localhost:5173/contact (form) in a second browser window.

If the database was seeded before day 3, run `python manage.py migrate` and `python manage.py seed_demo --reset` once. It replaces demo rows only.

The demo accounts are `admin`, `supervisor`, `agent`, `sales_rep` and `viewer` at `demo.example` (Bluekite Broadband), and the same names with `.marigold`, such as `agent.marigold@demo.example` (Marigold Kitchenware). They have no password unless you set `DEMO_PASSWORD` in `backend\.env` before seeding.

For your own account: `python manage.py bootstrap_admin --email you@example.com`.

`backend\.env` was made with new random secrets. On another computer, make one with `python scripts\generate_env.py`.

## Try the call centre

Use two browsers, or one normal and one private window.

1. Sign in as Support agent and set your state (top right) to Available.
2. In the other window sign in as Supervisor, open Wallboard and choose "Simulate incoming call". Pick the keys for Support and start the call.
3. The agent's phone rings. Accept, hold, transfer or end the call, then choose a disposition.
4. Sign in as Sales rep and choose "Start calling".

## Make it yours

1. `shared\product.json`: name, tagline, description, highlights, colours, roles, menu, features and your contact details (the table below).
2. `frontend\public\logo.svg`: your logo.
3. `frontend\src\pages\public\ForRecruitersPage.tsx`: features, architecture and guardrails.
4. `frontend\src\pages\public\LegalPages.tsx`: the Terms and Privacy pages are templates.
5. Another module: `docs\ADDING_A_MODULE.md`. The starter's example module, `notes`, is switched off under `features`.

## The product file

`shared/product.json` is the one configuration file. The API, the pages and the emails read it.

| Key | What it sets |
| --- | --- |
| `name`, `tagline`, `description`, `highlights` | The words on the home page, in titles and in emails |
| `slug` | Cookie and browser storage names. Do not change it after launch: everyone would be signed out |
| `roles` | Role keys, most powerful first. The order is the ranking. The first role owns new organisations |
| `defaultInviteRole` | The role offered first when inviting someone |
| `nav` | The menu. Each person sees only the pages their role may open |
| `features` | Switches: `registration`, `notes`, `assistant`, `recruitersPage`, `contactForm`. Off means the pages and the API both refuse |
| `assistant` | Its name, and extra topics it must refuse |
| `colors`, `colorsDark` | Every colour. A test fails when text becomes hard to read |
| `author` | Your links. The contact form appears only when `email` is filled in |

When you change a role key, change it in `shared/policy.json` too. The server refuses to start with a role it does not know, and the tests name what is missing.

## Test

```
cd backend
.venv\Scripts\activate
pytest

cd ..\frontend
npm test
npm run build
```

## More

- `docs\PRODUCT.md`: roles, modules and how things work
- `docs\TELEPHONY.md`: the simulated call centre, and how a real provider would plug in
- `docs\SALES.md`: leads, campaigns, the dialer and its rules
- `docs\SLA.md`: how ticket targets are counted, with examples
- `docs\PROGRESS.md`: what is done and what is next
- `docs\ADDING_A_MODULE.md`: add a business module, step by step
- `docs\DEPLOY.md`: put it online for free (Vercel, Render, Neon)
- `docs\EMAIL.md`: send real email
- `docs\AI.md`: the assistant, its limits and its tests
