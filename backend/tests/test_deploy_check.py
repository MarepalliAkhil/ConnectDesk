"""python manage.py deploy_check: what it finds, and that it never prints a secret."""

import os
from io import StringIO

import pytest
from django.core.management import call_command
from django.test.utils import override_settings

from contacts.models import Contact, email_index


def check(monkeypatch=None, **env) -> tuple[int, str]:
    out = StringIO()
    if monkeypatch:
        for name, value in env.items():
            monkeypatch.setenv(name, value)
    try:
        call_command("deploy_check", stdout=out)
        code = 0
    except SystemExit as exc:
        code = exc.code
    return code, out.getvalue()


def contact(org):
    return Contact.objects.for_org(org).create(
        name="Mina Das", email="mina@mailbox.in", email_bidx=email_index("mina@mailbox.in")
    )


@pytest.mark.django_db
def test_a_local_setup_passes_and_no_secret_is_printed(org):
    contact(org)
    code, text = check()
    assert code == 0 and "Ready." in text
    assert "keys and data" in text and "both keys read the stored data" in text
    for name in (
        "SECRET_KEY",
        "FIELD_ENCRYPTION_KEY",
        "BLIND_INDEX_KEY",
        "INTERNAL_TICK_SECRET",
        "DATABASE_URL",
    ):
        value = os.environ.get(name, "")
        assert value and value not in text, name


@pytest.mark.django_db
def test_keys_that_do_not_match_the_data_fail(org):
    contact(org)
    with override_settings(FIELD_ENCRYPTION_KEY_BYTES=os.urandom(32)):
        code, text = check()
    assert code == 1 and "FIELD_ENCRYPTION_KEY cannot read the stored data" in text
    with override_settings(BLIND_INDEX_KEY_BYTES=os.urandom(32)):
        code, text = check()
    assert code == 1 and "BLIND_INDEX_KEY differs" in text


@pytest.mark.django_db
def test_the_pooled_neon_address_and_quotes_fail(monkeypatch):
    url = os.environ["DATABASE_URL"]
    code, text = check(
        monkeypatch, DATABASE_URL="postgresql://u:p@ep-x-pooler.ap-southeast-1.aws.neon.tech/db"
    )
    assert code == 1 and "without -pooler" in text and "u:p@" not in text
    monkeypatch.setenv("DATABASE_URL", url)
    code, text = check(monkeypatch, INTERNAL_TICK_SECRET='"quoted-secret-quoted-secret-12345"')
    assert code == 1 and "has quotes or spaces" in text and "quoted-secret" not in text


@pytest.mark.django_db
def test_production_rules(monkeypatch):
    with override_settings(
        PRODUCTION=True,
        FRONTEND_DOMAIN="desk.vercel.app",
        CSRF_TRUSTED_ORIGINS=["https://desk.vercel.app"],
        WS_ALLOWED_ORIGINS=["https://other.example"],
        COOKIE_SECURE=True,
        DEBUG=True,
        ENV_FILE_LOADED=True,
    ):
        code, text = check(monkeypatch, FRONTEND_DOMAIN="desk.vercel.app")
    assert code == 1
    assert "WS_ALLOWED_ORIGINS    misses the Vercel domain" in text or "misses the Vercel domain" in text
    assert "DEBUG" in text and "on: only for your PC" in text
    assert "was read. On a deployment set DJANGO_LOAD_DOTENV=0" in text


@pytest.mark.django_db
def test_demo_sign_in_needs_demo_mode():
    with override_settings(DEMO_MODE=False, DEMO_LOGIN_ENABLED=True):
        code, text = check()
    assert code == 1 and "DEMO_LOGIN_ENABLED needs DEMO_MODE" in text
