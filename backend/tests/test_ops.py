"""Running it: health check, cron, start-up checks, production settings, contact form, bootstrap_admin."""

import os
import subprocess
import sys
import time
from datetime import timedelta

import pytest
from django.conf import settings as live
from django.core.management import CommandError, call_command
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.management.commands.bootstrap_admin import Command as Bootstrap
from accounts.models import User
from core import product, tasks
from core.models import AuditLog
from core.product import ProductConfigError
from notifications.models import EmailOutbox

from .conftest import PASSWORD, client_as, sign_in

TICK = {"HTTP_X_TICK_SECRET": live.INTERNAL_TICK_SECRET}


def test_ping_needs_no_database_and_accepts_any_host(db, django_assert_num_queries):
    with django_assert_num_queries(0):
        assert APIClient().get("/api/ping").data == {"status": "ok"}
        assert APIClient().get("/api/ping", HTTP_HOST="localhost:10000").status_code == 200
    assert APIClient().get("/api/demo/config", HTTP_HOST="evil.example").status_code == 400


def test_cron_needs_the_secret(users, django_assert_max_num_queries):
    for path in ("tick", "nightly"):
        url = f"/api/internal/{path}"
        assert APIClient().post(url).status_code == 403
        assert client_as(users["owner"]).post(url, HTTP_X_TICK_SECRET="wrong").status_code == 403
        assert APIClient().post(url, **TICK).status_code == 200
    with django_assert_max_num_queries(10):
        APIClient().post("/api/internal/tick", **TICK)


def test_one_failing_module_does_not_stop_the_others(db, monkeypatch):
    from notifications import scheduled

    monkeypatch.setattr(scheduled, "nightly", lambda now: 1 / 0)
    done = tasks.run_nightly()["tasks"]
    assert done["notifications_error"] == "ZeroDivisionError"
    assert (
        "expired_tokens_deleted" in done and "old_cards_deleted" in done and done["demo_reset"] == "skipped"
    )


def test_nightly_deletes_old_emails(db):
    old = EmailOutbox.objects.create(to_email="a@b.in", kind="x", subject="s", body="b")
    EmailOutbox.objects.update(created_at=timezone.now() - timedelta(days=31))
    tasks.run_nightly()
    assert not EmailOutbox.objects.filter(pk=old.pk).exists()


def test_robots_hides_private_pages(db):
    text = APIClient().get("/robots.txt").content.decode()
    assert "Disallow: /notes" in text and "Disallow: /for-recruiters" not in text


# ---------------------------------------------------------------- settings
KEYS = ("SECRET_KEY", "DATABASE_URL", "FIELD_ENCRYPTION_KEY", "BLIND_INDEX_KEY", "INTERNAL_TICK_SECRET")


def manage(*args, **changes):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("EMAIL_", "AI_", "DEMO_", "RENDER"))}
    env.update(
        {k: os.environ[k] for k in KEYS}, DJANGO_LOAD_DOTENV="0", DJANGO_SETTINGS_MODULE="config.settings"
    )
    for name in ("SITE_URL", "ALLOWED_HOSTS"):
        env.pop(name, None)
    env.update(changes)
    env = {k: v for k, v in env.items() if v is not None}
    return subprocess.run(  # noqa: S603 - fixed argv: this Python running manage.py
        [sys.executable, "manage.py", *args],
        cwd=live.BASE_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )


@pytest.mark.parametrize("name", KEYS)
def test_it_refuses_to_start_without_a_required_setting(name):
    result = manage("check", **{name: None})
    assert result.returncode != 0 and name in result.stderr


def test_it_refuses_weak_keys():
    assert "32 characters" in manage("check", SECRET_KEY="short").stderr
    assert "32 bytes" in manage("check", BLIND_INDEX_KEY="c2hvcnQ=").stderr
    same = os.environ["FIELD_ENCRYPTION_KEY"]
    assert "must differ" in manage("check", BLIND_INDEX_KEY=same).stderr


def test_production_settings_pass_djangos_deploy_check():
    production = {"PRODUCTION": "true", "FRONTEND_DOMAIN": "https://shop.vercel.app/"}
    result = manage("check", "--deploy", "--fail-level", "WARNING", **production)
    assert result.returncode == 0, result.stderr
    assert "FRONTEND_DOMAIN" in manage("check", PRODUCTION="true").stderr
    assert "DEBUG must be off" in manage("check", **production, DEBUG="true").stderr
    show = "from django.conf import settings as s; print(s.ALLOWED_HOSTS, s.CSRF_TRUSTED_ORIGINS, s.COOKIE_SECURE, s.DATABASES['default']['OPTIONS'], s.SITE_URL)"  # noqa: E501
    out = manage("shell", "-c", show, **production, RENDER_EXTERNAL_HOSTNAME="api.onrender.com").stdout
    assert "['api.onrender.com', 'shop.vercel.app'] ['https://shop.vercel.app'] True" in out
    assert "'sslmode': 'require'" in out and "https://shop.vercel.app" in out


def test_migrations_match_the_models(db):
    call_command("makemigrations", check=True, dry_run=True, verbosity=0)


# ---------------------------------------------------------------- the product file
@pytest.mark.parametrize(
    "change",
    [
        {"slug": "Has Spaces"},
        {"roles": [{"key": "owner", "label": "Owner"}]},
        {"roles": [{"key": "any", "label": "Any"}, {"key": "b1", "label": "B"}]},
        {"defaultInviteRole": "nobody"},
        {"features": {"notes": "yes"}},
    ],
)
def test_a_broken_product_file_is_refused(change):
    with pytest.raises(ProductConfigError):
        product.validate({**product.get_product(), **change})


def test_role_order_is_the_ranking():
    assert product.at_least("owner", "viewer") and product.at_least("member", "member")
    assert not product.at_least("viewer", "member") and not product.at_least("", "viewer")


# ---------------------------------------------------------------- contact form
def contact(**changes):
    body = {
        "name": "Asha",
        "email": "asha@mailbox.in",
        "message": "I would like to talk about your project.",
        "started_at": str((time.time() - 10) * 1000),
        **changes,
    }
    return APIClient().post("/api/contact", body, format="json")


@pytest.fixture
def author(monkeypatch):
    from core import contact as module

    config = {**product.get_product(), "author": {"name": "Me", "email": "me@mailbox.in"}}
    monkeypatch.setattr(module, "get_product", lambda: config)


def test_contact_form_reaches_the_author(db, author):
    assert contact().status_code == 202
    email = EmailOutbox.objects.get()
    assert email.to_email == "me@mailbox.in" and "asha@mailbox.in" in email.body
    assert contact(message="short").status_code == 400


def test_contact_form_quietly_drops_robots(db, author):
    for change in ({"website": "http://spam"}, {"started_at": str(time.time() * 1000)}, {"started_at": ""}):
        assert contact(**change).status_code == 202
    assert not EmailOutbox.objects.exists()


# ---------------------------------------------------------------- bootstrap_admin
@pytest.fixture
def terminal(monkeypatch):
    """Stands in for the keyboard: hidden passwords, then answers to questions."""

    def _use(passwords=(), answers=()):
        passwords, answers = iter(passwords), iter(answers)
        monkeypatch.setattr(Bootstrap, "interactive", lambda self: True)
        monkeypatch.setattr(Bootstrap, "getpass", staticmethod(lambda prompt: next(passwords)))
        monkeypatch.setattr(Bootstrap, "input", staticmethod(lambda prompt: next(answers)))

    return _use


def test_bootstrap_creates_the_operator_with_a_hidden_password(db, terminal, capsys):
    terminal(passwords=["password", "password", PASSWORD, "typo", PASSWORD, PASSWORD])
    call_command("bootstrap_admin", email="Me@Mailbox.in", name="Me", org="My Company")
    user = User.objects.get(email="me@mailbox.in")
    assert user.is_platform_admin and user.role == "owner" and user.org.name == "My Company"
    sign_in(user)
    assert PASSWORD not in capsys.readouterr().out
    assert PASSWORD not in str(AuditLog.objects.filter(action="admin.bootstrap").values().get())


def test_bootstrap_upgrades_an_existing_account_only_after_a_yes(users, terminal):
    member = users["member"]
    terminal(answers=["n"])
    call_command("bootstrap_admin", email=member.email)
    member.refresh_from_db()
    assert not member.is_platform_admin
    browser = sign_in(member)
    terminal(answers=["y", "n"])
    call_command("bootstrap_admin", email=member.email)
    member.refresh_from_db()
    assert member.is_platform_admin and member.role == "member"  # the operator, not a new owner
    assert browser.post("/api/auth/refresh").status_code == 401


def test_bootstrap_has_no_way_to_pass_a_password(db):
    with pytest.raises(CommandError, match="terminal"):
        call_command("bootstrap_admin", email="me@mailbox.in", name="Me", org="Mine")
    with pytest.raises(CommandError, match="demo"):
        call_command("bootstrap_admin", email="owner@demo.example")
    parser = Bootstrap().create_parser("manage.py", "bootstrap_admin")
    assert not any("password" in option for a in parser._actions for option in a.option_strings)


def test_no_secret_is_written_in_the_repository():
    root = live.BASE_DIR.parent
    example = (root / "backend" / ".env.example").read_text(encoding="utf-8")
    for line in example.splitlines():
        name, sep, value = line.partition("=")
        if sep and not line.startswith("#") and name.endswith(("KEY", "SECRET", "PASSWORD")):
            assert value == "", f"{name} has a value in .env.example"
