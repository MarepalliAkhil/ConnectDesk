"""Settings for pytest: fixed throwaway keys, fast hashing, local Postgres."""

import os

os.environ.setdefault("DJANGO_LOAD_DOTENV", "0")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-not-for-production-0123456789")
os.environ.setdefault("DATABASE_URL", "postgres://connectdesk:connectdesk@127.0.0.1:55833/connectdesk")
# Test-only keys: base64 of readable text.
os.environ.setdefault("FIELD_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
os.environ.setdefault("BLIND_INDEX_KEY", "ZmVkY2JhOTg3NjU0MzIxMGZlZGNiYTk4NzY1NDMyMTA=")
os.environ.setdefault("INTERNAL_TICK_SECRET", "test-internal-secret-0123456789")
os.environ.setdefault("ALLOWED_HOSTS", "testserver,localhost")
os.environ.setdefault("SITE_URL", "https://app.test")
os.environ.setdefault("DEMO_MODE", "false")
# Tests never send real email and never call an AI provider, whatever the shell has set.
os.environ["EMAIL_PROVIDER"] = "console"
os.environ["AI_PROVIDER"] = "fake"
os.environ["AI_ALLOW_NETWORK"] = "false"
for _name in (
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENAI_COMPAT_API_KEY",
    "EMAIL_HOST_USER",
    "EMAIL_HOST_PASSWORD",
    "BREVO_API_KEY",
    "EMAIL_ALLOWLIST",
    "REDIS_URL",
):
    os.environ.pop(_name, None)

from .settings import *  # noqa: E402,F403

# Argon2 is the production hasher (asserted in tests); MD5 keeps the suite fast.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
COOKIE_SECURE = False
# Quiet hours depend on the time of day; tests switch them on where they test them.
QUIET_HOURS_ENABLED = False
