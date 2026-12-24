"""The outbox: official layout, providers, allowlist, limits, retries, and no credentials anywhere."""

import json
import logging
import os
import subprocess
import sys
from datetime import timedelta
from unittest import mock

import pytest
from django.conf import settings as live
from django.core.management import CommandError, call_command
from django.utils import timezone

from core.product import get_product
from notifications import delivery
from notifications.models import EmailOutbox, EmailStatus
from notifications.services import notify, queue_email
from notifications.templates import render

from .conftest import client_as

PASSWORD = "abcd efgh ijkl mnop"  # shaped like a Gmail app password
API_KEY = "xkeysib-0123456789abcdef0123456789abcdef"


@pytest.fixture
def smtp(settings):
    settings.EMAIL_PROVIDER = "smtp"
    settings.EMAIL_HOST_USER = "sender@mailbox.in"
    settings.EMAIL_HOST_PASSWORD = PASSWORD
    return settings


def write(to="person@mailbox.in", **extra) -> EmailOutbox:
    return queue_email(
        to_email=to,
        subject="Hello",
        body="Hi,\n\nNews.\n\nhttps://app.test/notes",
        kind="note_shared",
        **extra,
    )


def test_every_email_uses_the_official_layout_and_escapes_its_text():
    plain, page = render(kind="note_shared", subject="A <b> title", body="Hi & bye\n\nhttps://app.test/notes")
    product = get_product()
    assert "Read the note: https://app.test/notes" in plain and "/profile" in plain
    assert product["name"] in page and product["colors"]["primary"] in page
    assert "A &lt;b&gt; title" in page and "Hi &amp; bye" in page
    assert 'href="https://app.test/notes"' in page


def test_console_logs_a_masked_address_and_never_the_text(
    db, caplog, django_capture_on_commit_callbacks, monkeypatch
):
    monkeypatch.setattr(logging.getLogger("connectdesk.email"), "propagate", True)
    caplog.set_level(logging.INFO, logger="connectdesk.email")
    with django_capture_on_commit_callbacks(execute=True):
        queue_email(to_email="asha@mailbox.in", subject="S", body="https://x.test/?token=abc", kind="invite")
    assert EmailOutbox.objects.get().status == EmailStatus.SENT
    assert "a***@mailbox.in" in caplog.text and "asha@" not in caplog.text and "token=abc" not in caplog.text


def test_smtp_sends_with_the_text_and_html_versions(db, smtp):
    with mock.patch("django.core.mail.backends.smtp.EmailBackend.send_messages", return_value=1) as send:
        email = write()
        assert delivery.deliver(email.pk) == EmailStatus.SENT
    message = send.call_args.args[0][0]
    assert message.to == ["person@mailbox.in"] and message.alternatives[0][1] == "text/html"
    assert get_product()["name"] in message.from_email


def test_brevo_request_carries_the_key_only_in_a_header(db, settings):
    settings.EMAIL_PROVIDER, settings.BREVO_API_KEY = "brevo", API_KEY
    answer = mock.MagicMock()
    answer.__enter__.return_value.read.return_value = b'{"messageId": "<1@brevo>"}'
    with mock.patch("urllib.request.urlopen", return_value=answer) as urlopen:
        email = write(attachment=("invite.ics", "text/calendar", "BEGIN:VCALENDAR"))
        assert delivery.deliver(email.pk) == EmailStatus.SENT
    request = urlopen.call_args.args[0]
    assert request.full_url == "https://api.brevo.com/v3/smtp/email"
    assert request.get_header("Api-key") == API_KEY and API_KEY not in request.data.decode()
    body = json.loads(request.data)
    assert body["to"] == [{"email": "person@mailbox.in"}] and body["attachment"][0]["name"] == "invite.ics"
    email.refresh_from_db()
    assert email.provider_message_id == "<1@brevo>"


def test_reserved_and_unlisted_addresses_are_held(db, smtp):
    smtp.EMAIL_ALLOWLIST = "me@mailbox.in, @ourteam.in"
    with mock.patch.object(delivery, "send_smtp") as send:
        for address in ("owner@demo.example", "x@example.com", "y@some.test", "other@mailbox.in"):
            assert delivery.deliver(write(address).pk) == EmailStatus.HELD
        for address in ("me@mailbox.in", "Any@ourteam.in"):
            assert delivery.deliver(write(address).pk) == EmailStatus.SENT
    assert send.call_count == 2


def test_limits_delay_an_email_and_never_drop_it(db, smtp):
    smtp.EMAIL_MAX_PER_RECIPIENT_PER_HOUR = 1
    now = timezone.now()
    with mock.patch.object(delivery, "send_smtp"):
        assert delivery.deliver(write().pk, now=now) == EmailStatus.SENT
        second = write()
        assert delivery.deliver(second.pk, now=now) == EmailStatus.QUEUED
        later = now + timedelta(minutes=61)
        assert delivery.retry_due(later) == 1
    second.refresh_from_db()
    assert second.status == EmailStatus.SENT


def test_failures_back_off_then_give_up_without_storing_a_secret(db, smtp, users):
    smtp.EMAIL_MAX_ATTEMPTS = 3
    email = write(org=users["owner"].org)
    now = timezone.now()
    with mock.patch.object(delivery, "send_smtp", side_effect=OSError(f"login {PASSWORD} refused")):
        assert delivery.deliver(email.pk, now=now) == EmailStatus.QUEUED
        assert delivery.retry_due(now) == 0  # not due yet: one minute first, then five
        assert delivery.retry_due(now + timedelta(minutes=2)) == 1
        assert delivery.retry_due(now + timedelta(minutes=10)) == 1
    email.refresh_from_db()
    assert email.status == EmailStatus.FAILED and email.attempts == 3
    assert PASSWORD not in email.last_error
    # An admin sends it again from the email log.
    with mock.patch.object(delivery, "send_smtp"):
        again = client_as(users["admin"]).post(f"/api/outbox/{email.pk}/retry")
    assert again.status_code == 200 and again.data["status"] == "sent"
    assert client_as(users["admin"]).post(f"/api/outbox/{email.pk}/retry").status_code == 400


def test_two_workers_never_send_the_same_email(db, smtp):
    email = write()
    with mock.patch.object(delivery, "send_smtp") as send:
        # While the first is sending, a second picks the same email up.
        send.side_effect = lambda _: delivery.deliver(email.pk, from_tick=True)
        delivery.deliver(email.pk)
    assert send.call_count == 1


def test_people_choose_which_emails_they_get(users):
    person = users["member"]
    client_as(person).put("/api/profile/notifications", {"prefs": {"updates": False}}, format="json")
    notify(person, kind="note_shared", title="Not by email")
    notify(person, kind="role_changed", title="By email")
    notify(person, org=None, kind="password_changed", title="Always")
    assert set(EmailOutbox.objects.values_list("subject", flat=True)) == {"By email", "Always"}
    unknown = client_as(person).put("/api/profile/notifications", {"prefs": {"nope": True}}, format="json")
    assert unknown.status_code == 400


def test_send_test_email_command(db, capsys):
    call_command("send_test_email", to="me@mailbox.in")
    assert "nothing left this machine" in capsys.readouterr().out
    with pytest.raises(CommandError):
        call_command("send_test_email", to="nonsense")


def import_settings(**extra):
    keep = ("SECRET_KEY", "DATABASE_URL", "FIELD_ENCRYPTION_KEY", "BLIND_INDEX_KEY", "INTERNAL_TICK_SECRET")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("EMAIL_", "AI_", "DEMO_", "RENDER"))}
    env.update({k: os.environ[k] for k in keep}, DJANGO_LOAD_DOTENV="0", **extra)
    code = "import config.settings as s; print(s.EMAIL_PROVIDER, s.COOKIE_SECURE, s.ALLOWED_HOSTS)"
    return subprocess.run(  # noqa: S603 - fixed argv: this Python importing the settings
        [sys.executable, "-c", code], cwd=live.BASE_DIR, env=env, capture_output=True, text=True, timeout=60
    )


def test_a_real_provider_without_credentials_does_not_start():
    assert "needs EMAIL_HOST_USER" in import_settings(EMAIL_PROVIDER="smtp").stderr
    assert "needs BREVO_API_KEY" in import_settings(EMAIL_PROVIDER="brevo").stderr
    assert "must be console, smtp or brevo" in import_settings(EMAIL_PROVIDER="pigeon").stderr
    assert import_settings(EMAIL_PROVIDER="brevo", BREVO_API_KEY=API_KEY).returncode == 0
