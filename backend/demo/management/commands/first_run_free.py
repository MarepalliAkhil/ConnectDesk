"""python manage.py first_run_free

First start of a free deployment. Run it once from your PC with DATABASE_URL pointing at Neon
(docs/DEPLOY.md, step 3): it applies every migration and, only with DEMO_MODE=true and only while the
database has no accounts, seeds the demo. It never resets anything, so it is safe to run again."""

import os

from django.conf import settings
from django.core.management import BaseCommand, CommandError, call_command
from django.db import OperationalError, connection


class Command(BaseCommand):
    help = "First run of a free deployment: migrate, and seed the demo into an empty database."

    def add_arguments(self, parser):
        parser.add_argument("--no-seed", action="store_true", help="Migrate only.")

    def handle(self, *args, **options):
        host = connection.settings_dict.get("HOST") or "localhost"
        self.stdout.write(f"Database: {connection.settings_dict.get('NAME')} on {host}")
        if os.environ.get("DJANGO_LOAD_DOTENV") != "0":
            self.stdout.write(
                self.style.WARNING(
                    "Warning: backend/.env is being read. Anything you did not set in this window (for "
                    "example FIELD_ENCRYPTION_KEY) comes from your LOCAL .env, and data encrypted with local "
                    "keys cannot be read by the deployed server. For a deployment, set DJANGO_LOAD_DOTENV=0 "
                    "and the production values first (docs/DEPLOY.md, step 3)."
                )
            )
        if "-pooler." in host:
            raise CommandError(
                "This is Neon's pooled address. Turn Connection pooling off in Neon's Connect box and use "
                "the address without -pooler (docs/DEPLOY.md, step 2)."
            )
        try:
            connection.ensure_connection()
        except OperationalError as exc:
            raise CommandError(f"Could not connect: {str(exc).strip().splitlines()[0]}") from None
        call_command("migrate", interactive=False, verbosity=1, stdout=self.stdout)

        from accounts.models import User

        if options["no_seed"]:
            self.stdout.write("Not seeding (--no-seed).")
        elif not settings.DEMO_MODE:
            self.stdout.write("Not seeding: DEMO_MODE is not on.")
        elif User.objects.exists():
            self.stdout.write("The database already has accounts: nothing was seeded or reset.")
        else:
            self.stdout.write("Adding the demo, one line per part (a few minutes over the internet):")
            call_command("seed_demo", stdout=self.stdout)
        self.stdout.write(
            self.style.SUCCESS("First run complete. Next: bootstrap_admin (your account), then deploy_check.")
        )
