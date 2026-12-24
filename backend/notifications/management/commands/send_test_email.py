"""python manage.py send_test_email --to you@gmail.com

Sends one branded test email straight away through the configured provider and prints the result. The usual
safety rails still apply (reserved domains, EMAIL_ALLOWLIST, limits). Credentials are never printed.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from core.product import get_product
from notifications import delivery
from notifications.models import EmailStatus
from notifications.services import queue_email


class Command(BaseCommand):
    help = "Send one branded test email with the configured provider and print the result."

    def add_arguments(self, parser):
        parser.add_argument("--to", required=True, help="The address to send the test email to.")

    def handle(self, *args, **options):
        to = options["to"].strip()
        try:
            validate_email(to)
        except ValidationError:
            raise CommandError("That is not a valid email address.") from None
        name = delivery.provider()
        loaded = "loaded" if settings.ENV_FILE_LOADED else "not found (using the environment only)"
        self.stdout.write(f"backend\\.env: {loaded}")
        self.stdout.write(f"Provider: {name}. From: {settings.DEFAULT_FROM_EMAIL}. To: {delivery.mask(to)}.")
        if name == "smtp" and settings.EMAIL_FROM_ADDRESS.lower() != settings.EMAIL_HOST_USER.lower():
            self.stdout.write(
                self.style.WARNING(
                    "EMAIL_FROM differs from EMAIL_HOST_USER: Gmail replaces the sender or marks the email "
                    "as spam. Leave EMAIL_FROM empty."
                )
            )
        email = queue_email(
            to_email=to,
            kind="test_email",
            subject=f"{get_product()['name']} test email",
            body=f"Hello,\n\nIf you can read this, email delivery works.\n\n{settings.SITE_URL}/",
            schedule_send=False,
        )
        delivery.deliver(email.pk)
        email.refresh_from_db()
        if email.status == EmailStatus.SENT and name == "console":
            self.stdout.write(
                self.style.WARNING("EMAIL_PROVIDER is console: nothing left this machine. See docs/EMAIL.md.")
            )
        elif email.status == EmailStatus.SENT:
            self.stdout.write(self.style.SUCCESS("Sent. Check the inbox, and the spam folder."))
        else:
            raise CommandError(f"Not sent: {email.hold_reason or email.last_error or 'refused'}.")
