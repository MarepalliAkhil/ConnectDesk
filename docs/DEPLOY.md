# Deploying for free

| Part | Service | What runs there |
| --- | --- | --- |
| Pages | Vercel (Hobby) | `frontend/`. It forwards `/api/*` to Render |
| API | Render (free web service) | Django and WebSockets in one process, from `backend/Dockerfile` |
| Database | Neon (free) | PostgreSQL, including uploaded files |
| Schedule | cron-job.org (free) | Calls three addresses on a timetable |

Free plans change. Check each service's current limits before you rely on them.

Order: secrets, Neon, Render, `vercel.json`, Vercel, `FRONTEND_DOMAIN`, schedule.

## 1. Make the secrets

In `cmd.exe`, run each command and save the result in a password manager.

| Name | Command |
| --- | --- |
| `SECRET_KEY` | `python -c "import secrets;print(secrets.token_urlsafe(50))"` |
| `FIELD_ENCRYPTION_KEY` | `python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"` |
| `BLIND_INDEX_KEY` | The same command again. It must be a different value |
| `INTERNAL_TICK_SECRET` | `python -c "import secrets;print(secrets.token_urlsafe(32))"` |

Make new ones. Do not reuse the values in your local `backend\.env`.

> **Never change `FIELD_ENCRYPTION_KEY` or `BLIND_INDEX_KEY` once the database holds data.** Phone numbers and uploaded files would become unreadable for good. Keep a second copy somewhere safe.

## 2. Neon: the database

1. Create a project in the Singapore region, with PostgreSQL 16 or newer.
2. Choose **Connect**, switch **Connection pooling off**, and copy the address. It must not contain `-pooler`.
3. Prepare the database from your PC. Put quotes around the whole `set` as shown, because the address contains `&`:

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
```

`DJANGO_LOAD_DOTENV=0` stops your local `.env` from being used by mistake. `first_run_free` creates the tables, and adds demo data only when the database has no accounts. `bootstrap_admin` asks for a password without showing it. Close the window afterwards.

## 3. Render: the API

1. Push the repository to GitHub.
2. Choose **New, Blueprint** and pick the repository. Render reads `render.yaml`.
3. Fill in the values it asks for. For `FRONTEND_DOMAIN`, type `example.vercel.app` for now.
4. When it is live, open `https://YOUR-SERVICE.onrender.com/api/ping`. It answers `{"status":"ok"}`.

If you create a **Web Service** by hand instead of a Blueprint:

| Setting | Value |
| --- | --- |
| Root Directory | empty |
| Dockerfile Path | `./backend/Dockerfile` |
| Docker Build Context | `.` |
| Health Check Path | `/api/ping` |

Environment values:

| Name | Value |
| --- | --- |
| `PRODUCTION` | `true` |
| `DEBUG` | `false` |
| `DJANGO_LOAD_DOTENV` | `0` |
| `NUM_PROXIES` | `2` |
| `DEMO_MODE`, `DEMO_LOGIN_ENABLED` | `true` for a public demo, `false` for a real product |
| `DATABASE_URL` | The Neon address without `-pooler`. **No quotes here**: Render would keep them |
| `SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `BLIND_INDEX_KEY`, `INTERNAL_TICK_SECRET` | Exactly the values of step 2 |
| `FRONTEND_DOMAIN` | Your Vercel domain **without** `https://` |
| `EMAIL_PROVIDER`, `BREVO_API_KEY`, `EMAIL_FROM` | Optional: `docs/EMAIL.md` |
| `AI_PROVIDER` and its key | Optional: `docs/AI.md` |

The server refuses to start when a needed value is missing or weak, and says which one in the log.

## 4. Put the Render address in `frontend/vercel.json`

Replace `REPLACE-WITH-RENDER-SERVICE.onrender.com` with your service's host. It appears once. Commit and push. The Vercel build fails while the placeholder is there. Live updates find the server from this line too.

## 5. Vercel: the pages

1. **Add New, Project**, and pick the repository.
2. **Root Directory**: `frontend`. Framework: **Vite**.
3. Keep **Include files outside the root directory** on. The build reads `shared/`.
4. No environment values are needed. Never put a secret here: everything on Vercel is public.
5. Deploy, and note the domain.

## 6. Tell Render the domain

In Render, open **Environment**, set `FRONTEND_DOMAIN` to the Vercel domain, and save. Then open the site and sign in.

## 7. The schedule

At cron-job.org, make three jobs that call the **Render** address:

| Job | Method and address | When |
| --- | --- | --- |
| Tick | POST `/api/internal/tick` | Every 15 minutes |
| Nightly | POST `/api/internal/nightly` | 02:30 every day |
| Keep awake (optional) | GET `/api/ping` | Every 14 minutes |

The first two need the header `X-Tick-Secret` with your `INTERNAL_TICK_SECRET`. Tick retries emails and sends morning summaries. Nightly deletes old data and rebuilds the demo.

Without the third job, Render sleeps after 15 quiet minutes and the next visitor waits up to a minute. The page says so and carries on by itself. Keeping it awake uses most of the free hours of one service.

## When something is wrong

| What you see | Usual cause |
| --- | --- |
| Render cannot find `shared` or the Dockerfile | Root Directory is not empty, or the build context is not `.` |
| "password authentication failed", or a strange host name | Quotes around `DATABASE_URL` in Render |
| Errors about prepared statements, or `first_run_free` refuses | The `-pooler` address |
| `DisallowedHost`, or every form says CSRF failed | `FRONTEND_DOMAIN` is wrong or starts with `https://` |
| "Try the demo" is missing | `DEMO_MODE` or `DEMO_LOGIN_ENABLED` is off, or `first_run_free` ran without `DEMO_MODE=true` |
| One page answers 404 online but works on your PC | It is missing from `:section(...)` in `vercel.json` |
| Toasts do not appear, but the bell updates | The Render address in `vercel.json` is wrong |
| Phone numbers are empty or uploads fail to open | The keys on Render differ from those used in step 2 |

## Backup

With Docker Desktop running:

```
cd /d C:\Users\akhim\Downloads
docker run --rm -v "%cd%":/backup postgres:17 pg_dump "postgresql://...neon.tech/neondb?sslmode=require" -Fc -f /backup/connectdesk.dump
```

Backups are useless without `FIELD_ENCRYPTION_KEY`. Keep both, in different places.
