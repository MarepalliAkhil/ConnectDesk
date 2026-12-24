"""Create your own account: the owner of an organisation and the operator of this deployment.

    python manage.py bootstrap_admin --email you@gmail.com [--name "Your Name"] [--org "Your Company"]

The password is asked for only with a hidden prompt (typed twice) and checked against the usual rules.
There is deliberately no --password option and no environment variable: a password on a command line or in
a file ends up in shell history, process lists and backups.

If the email already has an account, the command says so and asks before making it the operator; it can
also set a new password. Every change is audited, without the password. For production, run it on your own
PC with DATABASE_URL pointing at the production database (docs/DEPLOY.md).
"""

import getpass
import sys

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

from accounts.models import User
from accounts.services import revoke_sessions
from core.audit import audit
from demo.access import is_demo_email
from orgs.services import create_organisation

ATTEMPTS = 3


class Command(BaseCommand):
    help = "Create your own account (owner and operator), or make an existing account the operator."

    # Read through these so tests can stand in for the terminal.
    getpass = staticmethod(getpass.getpass)
    input = staticmethod(input)

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", default="", help="Your full name (asked for if missing).")
        parser.add_argument("--org", default="", help="Your organisation's name (asked for if missing).")

    def interactive(self) -> bool:
        return sys.stdin is not None and sys.stdin.isatty()

    def ask(self, question: str, given: str) -> str:
        answer = given.strip() or self.input(f"{question}: ").strip()
        if not answer:
            raise CommandError(f"{question} is needed.")
        return answer

    def ask_yes(self, question: str) -> bool:
        return self.input(f"{question} [y/N]: ").strip().lower() in ("y", "yes")

    def ask_password(self, user: User) -> str:
        for _ in range(ATTEMPTS):
            first = self.getpass("Password (hidden): ")
            if first != self.getpass("Password again: "):
                self.stderr.write("The two passwords are different. Try again.")
                continue
            try:
                validate_password(first, user=user)
            except ValidationError as exc:
                for message in exc.messages:
                    self.stderr.write(message)
                continue
            return first
        raise CommandError("No valid password after 3 tries. Nothing was changed.")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            raise CommandError("That is not a valid email address.") from None
        if is_demo_email(email):
            raise CommandError("Use your own address, not a demo account.")
        if not self.interactive():
            raise CommandError(
                "Run this in a terminal: the password is asked for with a hidden prompt and is never "
                "accepted as an argument or an environment variable."
            )
        user = User.objects.filter(email=email).first()
        if user is None:
            self.create(email, options)
        else:
            self.upgrade(user, options)

    def create(self, email: str, options) -> None:
        name = self.ask("Full name", options["name"])
        org_name = self.ask("Organisation name", options["org"])
        password = self.ask_password(User(email=email, full_name=name))
        with transaction.atomic():
            user = User.objects.create_user(
                email=email, full_name=name, password=password, is_platform_admin=True
            )
            org = create_organisation(org_name, user)
            audit(None, "admin.bootstrap", target=user, org=org, created=True)
        self.stdout.write(self.style.SUCCESS(f"Account created for {email}. Sign in at /login."))

    def upgrade(self, user: User, options) -> None:
        self.stdout.write(f"{user.email} already has an account.")
        if not user.is_platform_admin and not self.ask_yes("Make it the operator of this deployment?"):
            self.stdout.write("Nothing was changed.")
            return
        password = self.ask_password(user) if self.ask_yes("Set a new password?") else None
        org_name = "" if user.role else self.ask("Organisation name", options["org"])
        with transaction.atomic():
            user.is_platform_admin = user.is_active = True
            if password:
                user.set_password(password)
            user.save()
            if org_name:
                create_organisation(org_name, user)
            revoke_sessions(user)
            audit(None, "admin.bootstrap", target=user, created=False, new_password=bool(password))
        self.stdout.write(self.style.SUCCESS(f"{user.email} is the operator. Sign in at /login."))
