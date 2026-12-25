"""Django settings.

Every secret comes from the environment. The process refuses to start when a
required variable is missing, so a misconfigured deploy fails loudly instead of
running with weak defaults.
"""

import base64
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from django.core.exceptions import ImproperlyConfigured

from core.product import load as load_product

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> bool:
    """Minimal .env loader (standard library only). Real env vars win. Returns whether the file was read.
    utf-8-sig: Notepad can save the file with a byte-order mark, which would otherwise glue itself to
    the first key and silently drop it."""
    if os.environ.get("DJANGO_LOAD_DOTENV", "1") == "0":
        return False
    path = BASE_DIR / ".env"
    if not path.is_file():
        return False
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    return True


# True when backend/.env was found and read (send_test_email reports it; never values).
ENV_FILE_LOADED = _load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    value = env(name)
    return int(value) if value else default


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


REQUIRED_ENV = (
    "SECRET_KEY",
    "DATABASE_URL",
    "FIELD_ENCRYPTION_KEY",
    "BLIND_INDEX_KEY",
    "INTERNAL_TICK_SECRET",
)
_missing = [name for name in REQUIRED_ENV if not env(name)]
if _missing:
    raise ImproperlyConfigured(
        "Missing required environment variables: "
        + ", ".join(_missing)
        + ". For your PC, run scripts/generate_env.py: it writes backend/.env."
    )

DEBUG = env_bool("DEBUG", False)
SECRET_KEY = env("SECRET_KEY")
if len(SECRET_KEY) < 32:
    raise ImproperlyConfigured("SECRET_KEY must be at least 32 characters long.")


def _key_bytes(name: str) -> bytes:
    raw = env(name)
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except Exception as exc:  # binascii.Error, ValueError
        raise ImproperlyConfigured(f"{name} must be URL-safe base64.") from exc
    if len(key) != 32:
        raise ImproperlyConfigured(f"{name} must decode to exactly 32 bytes.")
    return key


FIELD_ENCRYPTION_KEY_BYTES = _key_bytes("FIELD_ENCRYPTION_KEY")
BLIND_INDEX_KEY_BYTES = _key_bytes("BLIND_INDEX_KEY")
if FIELD_ENCRYPTION_KEY_BYTES == BLIND_INDEX_KEY_BYTES:
    raise ImproperlyConfigured("FIELD_ENCRYPTION_KEY and BLIND_INDEX_KEY must differ.")
INTERNAL_TICK_SECRET = env("INTERNAL_TICK_SECRET")
if len(INTERNAL_TICK_SECRET) < 24:
    raise ImproperlyConfigured("INTERNAL_TICK_SECRET must be at least 24 characters long.")


# --- Production (Render) -------------------------------------------------------
# Render sets RENDER=true on every service. PRODUCTION=true applies the same rules anywhere else.
PRODUCTION = env_bool("PRODUCTION", env_bool("RENDER", False))
RENDER_EXTERNAL_HOSTNAME = env("RENDER_EXTERNAL_HOSTNAME")
FRONTEND_DOMAIN = env("FRONTEND_DOMAIN").removeprefix("https://").removeprefix("http://").strip("/")
if PRODUCTION:
    _prod_missing = [name for name in ("FRONTEND_DOMAIN",) if not env(name)]
    if _prod_missing:
        raise ImproperlyConfigured(
            "Missing required production environment variables: " + ", ".join(_prod_missing) + "."
        )
    if DEBUG:
        raise ImproperlyConfigured("DEBUG must be off in production.")


def _database(url: str) -> dict:
    parsed = urlparse(url)
    if parsed.scheme not in ("postgres", "postgresql"):
        raise ImproperlyConfigured("DATABASE_URL must be a postgres:// URL.")
    allowed_options = {"sslmode", "connect_timeout", "channel_binding"}
    options = {k: v[0] for k, v in parse_qs(parsed.query).items() if k in allowed_options}
    if PRODUCTION:
        options.setdefault("sslmode", "require")  # Neon needs TLS; never connect in clear text
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(parsed.path.lstrip("/")),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or ""),
        "CONN_MAX_AGE": env_int("DB_CONN_MAX_AGE", 0),
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": options,
    }


DATABASES = {"default": _database(env("DATABASE_URL"))}

if PRODUCTION:
    _frontend = f"https://{FRONTEND_DOMAIN}"
    ALLOWED_HOSTS = list(
        dict.fromkeys(h for h in [RENDER_EXTERNAL_HOSTNAME, FRONTEND_DOMAIN, *env_list("ALLOWED_HOSTS")] if h)
    )
    SITE_URL = (env("SITE_URL") or _frontend).rstrip("/")
    CSRF_TRUSTED_ORIGINS = list(dict.fromkeys([_frontend, *env_list("CSRF_TRUSTED_ORIGINS")]))
    WS_ALLOWED_ORIGINS = list(dict.fromkeys([_frontend, *env_list("WS_ALLOWED_ORIGINS")]))
else:
    ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
    SITE_URL = env("SITE_URL", "http://localhost:5173").rstrip("/")
    CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", SITE_URL)
    WS_ALLOWED_ORIGINS = env_list("WS_ALLOWED_ORIGINS", SITE_URL)
DEMO_MODE = env_bool("DEMO_MODE", False)
# One-click sign-in to the seeded demo accounts (For recruiters, sign-in page). It also needs DEMO_MODE,
# because the demo restrictions (no password change, no invites, no settings) only apply in demo mode.
DEMO_LOGIN_ENABLED = env_bool("DEMO_LOGIN_ENABLED", DEMO_MODE)

SHARED_DIR = Path(env("SHARED_DIR") or (BASE_DIR.parent / "shared"))
POLICY_PATH = SHARED_DIR / "policy.json"
PRODUCT_PATH = SHARED_DIR / "product.json"
PRODUCT = load_product(PRODUCT_PATH)
SLUG = PRODUCT["slug"]

INSTALLED_APPS = [
    "daphne",  # makes `runserver` serve WebSockets too (ASGI)
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "channels",
    "core",
    "orgs",
    "accounts",
    "files",
    "notifications",
    "ai",
    "demo",
    # Business modules (docs/ADDING_A_MODULE.md)
    "teams",
    "contacts",
    "inbox",
    "tickets",
    "calls",
    "sales",
    "kb",
    "deskai",
    "notes",  # LaunchPad's example, switched off in shared/product.json; the starter's tests use it
]

MIDDLEWARE = [
    # First: lets the platform's health check reach /api/ping whatever Host it sends (core/middleware.py).
    "core.middleware.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
TEMPLATES = []
APPEND_SLASH = False

AUTH_USER_MODEL = "accounts.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
# Forgot password: single-use links stored hashed, valid this many minutes, and at most this many reset
# emails per address per hour (on top of the per-IP throttle "password_reset").
PASSWORD_RESET_MINUTES = env_int("PASSWORD_RESET_MINUTES", 30)
PASSWORD_RESET_PER_EMAIL_PER_HOUR = env_int("PASSWORD_RESET_PER_EMAIL_PER_HOUR", 3)
INVITE_DAYS = env_int("INVITE_DAYS", 7)
SURVEY_DAYS = env_int("SURVEY_DAYS", 7)  # how long a satisfaction survey link works

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

# In-memory cache on one free instance; Redis only when REDIS_URL is set (several instances).
if env("REDIS_URL"):
    CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": env("REDIS_URL")}
    }
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# --- Cookies, CSRF and security headers ---------------------------------------
COOKIE_SECURE = True if PRODUCTION else env_bool("COOKIE_SECURE", not DEBUG)
# Named after the product, so several products on localhost never overwrite each other's session.
ACCESS_COOKIE = f"{SLUG}_access"
REFRESH_COOKIE = f"{SLUG}_refresh"
# Readable by the page and holding no secret: "someone may be signed in here". Without it the page does not
# ask /api/auth/me at all, so a visitor's browser logs no 401.
SESSION_HINT_COOKIE = f"{SLUG}_session"
CSRF_COOKIE_NAME = f"{SLUG}_csrf"
REFRESH_COOKIE_PATH = "/api/auth"
CSRF_COOKIE_SECURE = COOKIE_SECURE
CSRF_COOKIE_HTTPONLY = False  # the SPA reads it and echoes it in X-CSRFToken
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 31536000 if PRODUCTION else 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = PRODUCTION
SECURE_SSL_REDIRECT = PRODUCTION
# Render's health check calls /api/ping over the internal network without TLS.
SECURE_REDIRECT_EXEMPT = [r"^api/ping$"]
# HSTS preload needs control of the parent domain (onrender.com belongs to Render), so it stays off.
SILENCED_SYSTEM_CHECKS = ["security.W021"]

# --- Uploads -----------------------------------------------------------------
UPLOAD_MAX_BYTES = 5 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = UPLOAD_MAX_BYTES + 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
FILE_STORAGE_MODE = env("FILE_STORAGE_MODE", "db")  # "db" = compressed in PostgreSQL

# --- DRF / JWT -----------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["core.auth.CookieJWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["core.permissions.PolicyPermission"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "login": env("THROTTLE_LOGIN", "10/min"),
        "demo_login": env("THROTTLE_DEMO_LOGIN") or "30/hour",  # one-click demo sign-in, per IP
        "register": env("THROTTLE_REGISTER", "10/hour"),
        "password_reset": env("THROTTLE_PASSWORD_RESET", "5/hour"),
        "password_reset_check": env("THROTTLE_PASSWORD_RESET_CHECK", "60/hour"),
        "upload": env("THROTTLE_UPLOAD", "60/hour"),
        "contact": env("THROTTLE_CONTACT", "5/hour"),
        "invite": env("THROTTLE_INVITE", "30/hour"),
        "assistant": env("THROTTLE_ASSISTANT", "30/min"),
        # Public pages, per visitor IP
        "public_contact": env("THROTTLE_PUBLIC_CONTACT", "5/hour"),
        "public_chat_start": env("THROTTLE_PUBLIC_CHAT_START", "10/hour"),
        "public_chat_message": env("THROTTLE_PUBLIC_CHAT_MESSAGE", "20/min"),
        "public_survey": env("THROTTLE_PUBLIC_SURVEY", "30/hour"),
        "public_help": env("THROTTLE_PUBLIC_HELP", "120/min"),
        "receive_email": env("THROTTLE_RECEIVE_EMAIL", "60/hour"),
    },
    "NUM_PROXIES": env_int("NUM_PROXIES", 0),
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    "UNAUTHENTICATED_USER": "django.contrib.auth.models.AnonymousUser",
}
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 15 * 60

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "SIGNING_KEY": SECRET_KEY,
    "ALGORITHM": "HS256",
    # Tokens carry a fingerprint of the password hash: changing the password ends every session at once.
    "CHECK_REVOKE_TOKEN": True,
}

# --- Channels ------------------------------------------------------------------
REDIS_URL = env("REDIS_URL")
if REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {"hosts": [REDIS_URL]},
        }
    }
else:
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
WS_TICKET_TTL_SECONDS = 30

# --- Telephony (docs/TELEPHONY.md) ------------------------------------------------
# Only a simulation exists: no call ever reaches a phone line. A real provider would be added to
# calls/providers and chosen here.
TELEPHONY_PROVIDER = (env("TELEPHONY_PROVIDER") or "simulated").lower()
if TELEPHONY_PROVIDER != "simulated":
    raise ImproperlyConfigured("TELEPHONY_PROVIDER must be simulated: no other provider is built yet.")

# --- Email delivery (docs/EMAIL.md) ---------------------------------------------
# "console" logs one line per email and sends nothing (default; tests). "smtp" sends with a mailbox and
# an app password (your PC). "brevo" uses Brevo over HTTPS (Render's free plan blocks SMTP ports).
# Credentials come only from the environment, never from code.
EMAIL_PROVIDER = (env("EMAIL_PROVIDER") or "console").lower()
if EMAIL_PROVIDER not in ("console", "smtp", "brevo"):
    raise ImproperlyConfigured("EMAIL_PROVIDER must be console, smtp or brevo.")
EMAIL_FROM_NAME = env("EMAIL_FROM_NAME") or PRODUCT["name"]
EMAIL_FROM_ADDRESS = env("EMAIL_FROM") or env("EMAIL_HOST_USER") or f"no-reply@{SLUG}.example"
DEFAULT_FROM_EMAIL = f"{EMAIL_FROM_NAME} <{EMAIL_FROM_ADDRESS}>"
# Where replies go. Empty: the author email in shared/product.json, else the sender.
EMAIL_REPLY_TO = env("EMAIL_REPLY_TO", "")
# Quiet hours hold non-essential notifications and emails (each person switches their own on).
QUIET_HOURS_ENABLED = env_bool("QUIET_HOURS_ENABLED", True)
EMAIL_HOST = env("EMAIL_HOST") or "smtp.gmail.com"
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True) if env("EMAIL_USE_TLS") else True
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
# Google shows App Passwords in four groups ("abcd efgh ijkl mnop"); the spaces are not part of it.
if len(EMAIL_HOST_PASSWORD.replace(" ", "")) == 16 and EMAIL_HOST_PASSWORD.replace(" ", "").isalpha():
    EMAIL_HOST_PASSWORD = EMAIL_HOST_PASSWORD.replace(" ", "")
BREVO_API_KEY = env("BREVO_API_KEY", "")
EMAIL_TIMEOUT = env_int("EMAIL_TIMEOUT", 15)
# Comma-separated addresses or @domains. When set, real emails go only there; the rest stay
# in the outbox as "held" (handy for demos with real inboxes).
EMAIL_ALLOWLIST = env("EMAIL_ALLOWLIST", "")
EMAIL_MAX_PER_RECIPIENT_PER_HOUR = env_int("EMAIL_MAX_PER_RECIPIENT_PER_HOUR", 10)
EMAIL_MAX_PER_HOUR = env_int("EMAIL_MAX_PER_HOUR", 60)
EMAIL_DAILY_CAP = env_int("EMAIL_DAILY_CAP", 250)
EMAIL_MAX_ATTEMPTS = env_int("EMAIL_MAX_ATTEMPTS", 5)
# Local development: `runserver` starts a small background worker that sends queued emails (retries
# after a failure, emails waiting for a rate-limit window, any left behind by a restart) every
# EMAIL_WORKER_SECONDS. In production the tick (cron) does this. Off with EMAIL_DEV_WORKER=false.
EMAIL_DEV_WORKER = env_bool("EMAIL_DEV_WORKER", DEBUG and not PRODUCTION)
EMAIL_WORKER_SECONDS = env_int("EMAIL_WORKER_SECONDS", 30)
if EMAIL_PROVIDER == "smtp" and not (EMAIL_HOST_USER and EMAIL_HOST_PASSWORD):
    raise ImproperlyConfigured("EMAIL_PROVIDER=smtp needs EMAIL_HOST_USER and EMAIL_HOST_PASSWORD.")
if EMAIL_PROVIDER == "brevo" and not BREVO_API_KEY:
    raise ImproperlyConfigured("EMAIL_PROVIDER=brevo needs BREVO_API_KEY.")
# Django's own mail helpers never send by themselves; everything goes through notifications.delivery.
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    # Email logs carry the masked recipient and kind only (never bodies or credentials).
    "loggers": {"connectdesk.email": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}

# --- AI (docs/AI.md) --------------------------------------------------------------
# The provider and its keys come from the environment only. The default "fake" provider is deterministic
# and never leaves the machine. Whether the AI is used at all is a switch per organisation (off by
# default); without it, or on any failure, the assistant answers in its rule-based basic mode.
AI_PROVIDER = (env("AI_PROVIDER") or "fake").lower()
if AI_PROVIDER not in ("fake", "anthropic", "gemini", "openai-compatible"):
    raise ImproperlyConfigured("AI_PROVIDER must be fake, anthropic, gemini or openai-compatible.")
AI_CHAT_MODEL = env("AI_CHAT_MODEL", "")
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", "")
GEMINI_API_KEY = env("GEMINI_API_KEY", "")
OPENAI_COMPAT_BASE_URL = env("OPENAI_COMPAT_BASE_URL", "").rstrip("/")
OPENAI_COMPAT_API_KEY = env("OPENAI_COMPAT_API_KEY", "")
# Prices per million tokens in the currency of shared/product.json, used to estimate spending.
AI_PRICE_INPUT_PER_MTOK = env("AI_PRICE_INPUT_PER_MTOK") or "0"
AI_PRICE_OUTPUT_PER_MTOK = env("AI_PRICE_OUTPUT_PER_MTOK") or "0"
# You pay the provider, so this cap covers every organisation together, whatever budget each one sets.
AI_PLATFORM_MONTHLY_BUDGET = env("AI_PLATFORM_MONTHLY_BUDGET") or "500"
# Outbound calls from the adapter. Tests set this to false: any attempt to call out fails the test.
AI_ALLOW_NETWORK = env_bool("AI_ALLOW_NETWORK", True)
AI_CONSENT_VERSION = "v1"
