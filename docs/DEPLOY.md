# Deploying for free

| Part | Service | What runs there |
| --- | --- | --- |
| Pages | Vercel (Hobby) | `frontend/`. It forwards `/api/*` to Render |
| API | Render (free web service) | Django and WebSockets (Channels, Daphne) in one process, from `backend/Dockerfile` |
| Database | Neon (free), Singapore | PostgreSQL, including uploaded files |
| Schedule | cron-job.org (free) | Calls three addresses on a timetable |

Free plans change. Check each service's current limits before you rely on them.

Order: secrets, Neon, prepare the database from your PC, Render, `vercel.json`, Vercel, `FRONTEND_DOMAIN`, schedule, `deploy_check`.

## 1. Make the secrets

In `cmd.exe`, run each command and keep the result in a password manager.

| Name | Command |
| --- | --- |
| `SECRET_KEY` | `python -c "import secrets;print(secrets.token_urlsafe(50))"` |
| `FIELD_ENCRYPTION_KEY` | `python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"` |
| `BLIND_INDEX_KEY` | The same command again. It must be a different value |
| `INTERNAL_TICK_SECRET` | `python -c "import secrets;print(secrets.token_urlsafe(32))"` |

Make new ones. Do not reuse the values in your local `backend\.env`.

> **Never change `FIELD_ENCRYPTION_KEY` or `BLIND_INDEX_KEY` once the database holds data.** Email addresses, phone numbers and uploaded files would become unreadable for good, and search by email or phone would stop finding anyone. Keep a second copy somewhere safe. `deploy_check` tells you when the keys no longer match the data.

## 2. Neon: the database

1. Create a project in the **Singapore** region (AWS ap-southeast-1), PostgreSQL 16 or newer.
2. Choose **Connect**, switch **Connection pooling off**, and copy the connection string. It must **not** contain `-pooler`. It looks like `postgresql://neondb_owner:...@ep-xxxx.ap-southeast-1.aws.neon.tech/neondb?sslmode=require`.
3. Keep it without quotes. You will paste it into Render exactly as Neon shows it.

## 3. Prepare the database from your PC

In a **new** `cmd.exe` window. The quotes go around the whole `set` (the address contains `&`), never inside the value:

```
cd /d C:\Users\akhim\Downloads\connectdesk\backend
.venv\Scripts\activate
set "DJANGO_LOAD_DOTENV=0"
set "DATABASE_URL=postgresql://...neon.tech/neondb?sslmode=require"
set "SECRET_KEY=..."
set "FIELD_ENCRYPTION_KEY=..."
set "BLIND_INDEX_KEY=..."
set "INTERNAL_TICK_SECRET=..."
set "DEMO_MODE=true"
python manage.py first_run_free
python manage.py bootstrap_admin --email you@example.com
python manage.py deploy_check
```

- `DJANGO_LOAD_DOTENV=0` stops your local `backend\.env` from filling in what you did not set. Without it, the demo data would be encrypted with your **local** keys and the server could not read it.
- `first_run_free` applies the migrations and, only when the database has no accounts, adds the demo. It prints one line per part (people, contacts, tickets, calls, sales, articles, Desk AI) with how long it took. The demo is written in bulk, about 3,000 queries in all, so it takes a few minutes over the internet. It never resets anything and is safe to run again.
- `bootstrap_admin` asks for your password without showing it.
- `deploy_check` should end with "Ready". Here it says PRODUCTION is off; that is expected on your PC.

Close the window afterwards: the secrets were only in it.

## 4. Render: the API

1. Push the repository to GitHub.
2. Choose **New, Web Service** (or **New, Blueprint**, which reads `render.yaml` and fills in most of this) and pick the repository.

| Setting | Value |
| --- | --- |
| Language | Docker |
| Region | Singapore (next to the database) |
| Instance type | Free |
| Root Directory | **empty** |
| Dockerfile Path | `./backend/Dockerfile` |
| Docker Build Context Directory | `.` |
| Health Check Path | `/api/ping` |

3. Environment values. Paste them **without quotes**: Render keeps quotes as part of the value.

| Name | Example | Required |
| --- | --- | --- |
| `PRODUCTION` | `true` | yes |
| `DEBUG` | `false` | yes |
| `DJANGO_LOAD_DOTENV` | `0` | yes |
| `DATABASE_URL` | `postgresql://neondb_owner:xxxx@ep-xxxx.ap-southeast-1.aws.neon.tech/neondb?sslmode=require` | yes, the address without `-pooler` |
| `SECRET_KEY` | 50 or more random characters (step 1) | yes |
| `FIELD_ENCRYPTION_KEY` | 44 characters ending in `=` (step 1) | yes, the value used in step 3 |
| `BLIND_INDEX_KEY` | 44 characters ending in `=`, different (step 1) | yes, the value used in step 3 |
| `INTERNAL_TICK_SECRET` | 43 random characters (step 1) | yes |
| `FRONTEND_DOMAIN` | `connectdesk-demo.vercel.app`, **without** `https://` | yes. Use `example.vercel.app` until step 7 |
| `NUM_PROXIES` | `2` (Vercel, then Render's own proxy) | yes |
| `DEMO_MODE` | `true` for the public demo, `false` for a real business | yes |
| `DEMO_LOGIN_ENABLED` | `true` for the one-click demo buttons | yes, needs `DEMO_MODE` |
| `AI_PROVIDER` | `fake` (default: no AI service, nothing leaves the server) | no |
| `AI_CHAT_MODEL`, `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` / `OPENAI_COMPAT_BASE_URL` + `OPENAI_COMPAT_API_KEY` | only with a real provider (`docs/AI.md`) | no |
| `AI_PRICE_INPUT_PER_MTOK`, `AI_PRICE_OUTPUT_PER_MTOK`, `AI_PLATFORM_MONTHLY_BUDGET` | `0`, `0`, `500` | no |
| `EMAIL_PROVIDER` | `console` (emails are logged, not sent), `brevo` or `smtp` | no |
| `BREVO_API_KEY`, `EMAIL_FROM`, `EMAIL_FROM_NAME`, `EMAIL_REPLY_TO` | with Brevo (`docs/EMAIL.md`) | no |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | with SMTP | no |
| `LOG_LEVEL` | `INFO` | no |
| `SITE_URL`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `WS_ALLOWED_ORIGINS` | only for a second domain; `FRONTEND_DOMAIN` already sets them | no |

Do **not** set `REDIS_URL`: the free plan runs one instance, and the Dockerfile starts exactly one Daphne process, so live updates use Channels' in-memory layer. With two instances, or more than one process, live updates would need Redis. Render sets `PORT`, `RENDER` and `RENDER_EXTERNAL_HOSTNAME` by itself.

4. Deploy. The container applies migrations, then starts. When it is live, `https://YOUR-SERVICE.onrender.com/api/ping` answers `{"status":"ok"}`.

The server refuses to start when a required value is missing or weak, and says which one in the log.

## 5. Put the Render address in `frontend/vercel.json`

Replace `REPLACE-WITH-RENDER-SERVICE.onrender.com` with your service's host (for example `connectdesk-api.onrender.com`). It appears once. Commit and push. The Vercel build **fails** while the placeholder is still there. Live updates (WebSocket) connect straight to that host, because Vercel cannot forward WebSockets.

## 6. Vercel: the pages

1. **Add New, Project**, and pick the repository.
2. **Root Directory**: `frontend`. Framework: **Vite**.
3. Keep **Include files outside the root directory** on. The build reads `shared/`.
4. No environment values. Never put a secret here: everything on Vercel is public.
5. Deploy, and note the domain.

## 7. Tell Render the domain

In Render, **Environment**: set `FRONTEND_DOMAIN` to the Vercel domain, **without** `https://`, and save. Render restarts. It allows that domain for the API, for forms (CSRF) and for WebSockets. Then open the site and try the demo.

## 8. The schedule (cron-job.org)

Three jobs. Set each job's time zone to **Asia/Kolkata**, and call the **Render** address, not Vercel.

| Job | Method and address | When | Header |
| --- | --- | --- | --- |
| Keep awake | GET `https://YOUR-SERVICE.onrender.com/api/ping` | every 14 minutes, 08:00 to 23:00 (demo hours) | none |
| Tick | POST `https://YOUR-SERVICE.onrender.com/api/internal/tick` | every 5 minutes | `X-Tick-Secret: <INTERNAL_TICK_SECRET>` |
| Nightly | POST `https://YOUR-SERVICE.onrender.com/api/internal/nightly` | every day at 02:30 | `X-Tick-Secret: <INTERNAL_TICK_SECRET>` |

- Tick applies what fell due: ticket target warnings and escalations, simulated calls that are under way, late callbacks, follow-up reminders, email retries and morning summaries. Each task is idempotent, so a missed or repeated tick does no harm.
- Nightly deletes old data and rebuilds the demo businesses (only with `DEMO_MODE=true`). It answers at once and rebuilds in the background.
- Render's free service sleeps after 15 quiet minutes, and the next visitor waits up to a minute; the page says so and carries on by itself. The keep-awake job prevents that during demo hours. A service awake all month would use most of the free hours, which is why it stops at night.

## 9. Check it

From your PC, with the same window setup as step 3 plus the production values:

```
set "PRODUCTION=true"
set "DEBUG=false"
set "NUM_PROXIES=2"
set "FRONTEND_DOMAIN=connectdesk-demo.vercel.app"
python manage.py deploy_check
```

It checks, without printing any secret: the required values, quotes around them, `.env` not read, DEBUG off, the two keys differ, `FRONTEND_DOMAIN` has no `https://`, the domain is allowed for CSRF and WebSockets, secure cookies, `NUM_PROXIES`, the live-update layer, demo settings, the Neon address (direct, TLS), the connection and PostgreSQL version, migrations, **that both keys can read the data already stored**, the AI provider and email. It exits with code 1 when something failed.

## When something is wrong

| What you see | Usual cause |
| --- | --- |
| Render cannot find `shared` or the Dockerfile | Root Directory is not empty, or the build context is not `.` |
| "password authentication failed", or a strange host name | Quotes around `DATABASE_URL` in Render |
| Errors about prepared statements, or `first_run_free` refuses | The `-pooler` address |
| `DisallowedHost`, or every form says CSRF failed | `FRONTEND_DOMAIN` is wrong, or still `example.vercel.app` |
| "Try the demo" is missing | `DEMO_MODE` or `DEMO_LOGIN_ENABLED` is off, or `first_run_free` ran without `DEMO_MODE=true` |
| One page answers 404 online but works on your PC | It is missing from `:section(...)` in `vercel.json` |
| Toasts and the softphone do not update live, but a reload does | The Render address in `vercel.json` is wrong, or `FRONTEND_DOMAIN` is |
| Phone numbers or emails are empty, uploads fail to open | The keys on Render differ from those used in step 3: `deploy_check` says "cannot read the stored data" |
| Tick or nightly answer 403 | The `X-Tick-Secret` header is missing or differs from `INTERNAL_TICK_SECRET` |

## Backup

With Docker Desktop running:

```
cd /d C:\Users\akhim\Downloads
docker run --rm -v "%cd%":/backup postgres:17 pg_dump "postgresql://...neon.tech/neondb?sslmode=require" -Fc -f /backup/connectdesk.dump
```

Backups are useless without `FIELD_ENCRYPTION_KEY` and `BLIND_INDEX_KEY`. Keep them, in a different place from the dump.
