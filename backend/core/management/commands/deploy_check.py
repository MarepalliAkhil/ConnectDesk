"""python manage.py deploy_check

A checklist for a deployment (docs/DEPLOY.md). It reads the settings this process was started with and the
database they point at, and says what is ready, what to look at and what will not work. It never prints a
secret: only names, lengths and whether things match.

Exit code 1 when anything failed, so it can run in a build or before going live."""

import os
from urllib.parse import urlparse

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import DatabaseError, connection
from django.db.migrations.executor import MigrationExecutor

OK, WARN, FAIL = "ok", "warn", "FAIL"
REQUIRED = ("SECRET_KEY", "DATABASE_URL", "FIELD_ENCRYPTION_KEY", "BLIND_INDEX_KEY", "INTERNAL_TICK_SECRET")
PRODUCTION_REQUIRED = ("FRONTEND_DOMAIN",)


class Command(BaseCommand):
    help = "Check settings, environment values and the database before going live. Prints no secrets."

    def handle(self, *args, **options):
        self.results = []
        self.environment()
        self.web()
        self.database()
        self.services()
        width = max(len(name) for _, name, _ in self.results)
        for level, name, text in self.results:
            style = {OK: self.style.SUCCESS, WARN: self.style.WARNING, FAIL: self.style.ERROR}[level]
            self.stdout.write(f"{style(f'{level:<4}')}  {name:<{width}}  {text}")
        failed = sum(1 for level, *_ in self.results if level == FAIL)
        warned = sum(1 for level, *_ in self.results if level == WARN)
        self.stdout.write("")
        if failed:
            self.stdout.write(self.style.ERROR(f"{failed} failed, {warned} to look at."))
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS(f"Ready. {warned} to look at."))

    def add(self, level, name, text):
        self.results.append((level, name, text))

    # ------------------------------------------------------------ environment values
    def environment(self):
        missing = [n for n in REQUIRED if not os.environ.get(n, "").strip()]
        self.add(
            FAIL if missing else OK,
            "required values",
            f"missing: {', '.join(missing)}" if missing else "all set",
        )
        for name in REQUIRED + PRODUCTION_REQUIRED:
            raw = os.environ.get(name, "")
            if raw and (raw != raw.strip() or raw[0] in "\"'" or raw[-1] in "\"'"):
                self.add(FAIL, name, "has quotes or spaces around it: Render keeps them as part of the value")
        if settings.ENV_FILE_LOADED:
            self.add(
                FAIL if settings.PRODUCTION else WARN,
                "backend/.env",
                "was read. On a deployment set DJANGO_LOAD_DOTENV=0, so only the values you set are used",
            )
        else:
            self.add(OK, "backend/.env", "not read (DJANGO_LOAD_DOTENV=0)")
        self.add(
            OK if settings.PRODUCTION else WARN,
            "PRODUCTION",
            "on" if settings.PRODUCTION else "off: local settings",
        )
        if settings.DEBUG:
            self.add(FAIL if settings.PRODUCTION else WARN, "DEBUG", "on: only for your PC")
        else:
            self.add(OK, "DEBUG", "off")
        if settings.FIELD_ENCRYPTION_KEY_BYTES == settings.BLIND_INDEX_KEY_BYTES:
            self.add(FAIL, "encryption keys", "FIELD_ENCRYPTION_KEY and BLIND_INDEX_KEY are the same")
        else:
            self.add(OK, "encryption keys", "two different 32-byte keys")

    # ------------------------------------------------------------ the web side
    def web(self):
        domain = os.environ.get("FRONTEND_DOMAIN", "").strip()
        if not settings.PRODUCTION:
            self.add(WARN, "FRONTEND_DOMAIN", "not checked outside production")
        elif not domain:
            self.add(
                FAIL, "FRONTEND_DOMAIN", "missing: the Vercel domain, for example connectdesk.vercel.app"
            )
        elif "://" in domain or "/" in domain:
            self.add(WARN, "FRONTEND_DOMAIN", "write the domain only, without https:// or a path")
        else:
            self.add(OK, "FRONTEND_DOMAIN", domain)
        if settings.PRODUCTION:
            origin = f"https://{settings.FRONTEND_DOMAIN}"
            for name, values in (
                ("CSRF_TRUSTED_ORIGINS", settings.CSRF_TRUSTED_ORIGINS),
                ("WS_ALLOWED_ORIGINS", settings.WS_ALLOWED_ORIGINS),
            ):
                self.add(
                    OK if origin in values else FAIL,
                    name,
                    "includes the Vercel domain" if origin in values else "misses the Vercel domain",
                )
            self.add(
                OK if settings.COOKIE_SECURE else FAIL,
                "secure cookies",
                "on" if settings.COOKIE_SECURE else "off",
            )
            self.add(
                OK if settings.SECURE_SSL_REDIRECT else WARN,
                "HTTPS redirect",
                "on" if settings.SECURE_SSL_REDIRECT else "off",
            )
            if settings.REST_FRAMEWORK.get("NUM_PROXIES") != 2:
                self.add(WARN, "NUM_PROXIES", "is not 2: behind Vercel and Render, limits per visitor need 2")
            else:
                self.add(OK, "NUM_PROXIES", "2")
        layer = settings.CHANNEL_LAYERS["default"]["BACKEND"].rsplit(".", 1)[-1]
        if layer == "InMemoryChannelLayer":
            self.add(
                OK, "live updates", "in memory: right for ONE server process (the Dockerfile starts one)"
            )
        else:
            self.add(OK, "live updates", layer)
        if settings.DEMO_LOGIN_ENABLED and not settings.DEMO_MODE:
            self.add(FAIL, "demo", "DEMO_LOGIN_ENABLED needs DEMO_MODE too")
        else:
            on = {True: "on", False: "off"}
            mode, login = on[settings.DEMO_MODE], on[settings.DEMO_LOGIN_ENABLED]
            self.add(OK, "demo", f"demo mode {mode}, one-click sign-in {login}")

    # ------------------------------------------------------------ the database
    def database(self):
        url = urlparse(os.environ.get("DATABASE_URL", ""))
        host = url.hostname or ""
        if "-pooler" in host:
            self.add(FAIL, "database address", "is Neon's pooled address: use the one without -pooler")
        elif host.endswith(".neon.tech"):
            self.add(OK, "database address", "Neon, direct (not pooled)")
        else:
            self.add(
                WARN if settings.PRODUCTION else OK, "database address", "not Neon" if host else "missing"
            )
        options = settings.DATABASES["default"].get("OPTIONS", {})
        if settings.PRODUCTION and options.get("sslmode") not in ("require", "verify-ca", "verify-full"):
            self.add(FAIL, "database TLS", "sslmode is not require")
        try:
            with connection.cursor() as cursor:
                cursor.execute("SHOW server_version_num")
                version = int(cursor.fetchone()[0]) // 10000
        except DatabaseError as exc:
            self.add(FAIL, "database", f"cannot connect: {type(exc).__name__}")
            return
        self.add(OK if version >= 16 else WARN, "database", f"connected, PostgreSQL {version}")
        plan = MigrationExecutor(connection).migration_plan(
            MigrationExecutor(connection).loader.graph.leaf_nodes()
        )
        self.add(
            OK if not plan else FAIL,
            "migrations",
            "all applied" if not plan else f"{len(plan)} not applied: run migrate",
        )
        if plan:
            return
        self.keys_match_data()

    def keys_match_data(self):
        """The keys must be the ones the data was written with: decrypt one address and check its index."""
        from contacts.models import Contact, email_index

        try:  # the address is decrypted as it is read
            row = Contact._base_manager.exclude(email_bidx="").only("email", "email_bidx").first()
        except Exception:  # noqa: BLE001 - a wrong key fails inside the cipher
            self.add(
                FAIL,
                "keys and data",
                "FIELD_ENCRYPTION_KEY cannot read the stored data: it is not the key it was written with",
            )
            return
        if row is None:
            self.add(OK, "keys and data", "no encrypted contact yet: nothing to compare")
            return
        if email_index(row.email) != row.email_bidx:
            self.add(FAIL, "keys and data", "BLIND_INDEX_KEY differs from the one the data was written with")
        else:
            self.add(OK, "keys and data", "both keys read the stored data")

    # ------------------------------------------------------------ services
    def services(self):
        from ai.control import provider_configured

        name = settings.AI_PROVIDER
        if not provider_configured():
            self.add(FAIL, "AI provider", f"{name} needs its model name and key")
        else:
            self.add(
                OK,
                "AI provider",
                f"{name}" + (" (no AI service: nothing leaves the server)" if name == "fake" else ""),
            )
        self.add(OK, "telephony", "simulated: no call reaches a phone line")
        email = settings.EMAIL_PROVIDER
        if email == "console":
            self.add(WARN if settings.PRODUCTION else OK, "email", "console: emails are logged, not sent")
        elif email == "brevo" and not settings.BREVO_API_KEY:
            self.add(FAIL, "email", "brevo needs BREVO_API_KEY")
        elif email == "smtp" and not (settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD):
            self.add(FAIL, "email", "smtp needs EMAIL_HOST_USER and EMAIL_HOST_PASSWORD")
        else:
            self.add(OK, "email", email)
