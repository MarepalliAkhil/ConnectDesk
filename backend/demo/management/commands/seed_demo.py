"""python manage.py seed_demo [--reset]

    seed_demo            add whatever demo data is missing (safe to run again)
    seed_demo --reset    remove the demo data and build it again

Only demo rows are ever deleted (demo/safety.py): real accounts and organisations are never touched."""

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from demo.safety import DemoResetRefused, delete_demo_data
from demo.seed import seed_demo


class Command(BaseCommand):
    help = "Seed the demo organisation (idempotent). --reset rebuilds it."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Remove the demo data first.")

    def progress(self, business, section, count, seconds):
        self.stdout.write(f"  {business:<9} {section:<9} {count:>5}  {seconds:5.1f} s")
        self.stdout.flush()

    def handle(self, *args, **options):
        self.stdout.write(f"Database: {connection.settings_dict.get('NAME')}")
        try:
            with transaction.atomic():
                if options["reset"]:
                    self.stdout.write(f"Removed {delete_demo_data()} demo rows.")
                counts = seed_demo(progress=self.progress)
        except DemoResetRefused as exc:
            raise CommandError(str(exc)) from exc
        summary = ", ".join(f"{k}: {v}" for k, v in counts.items())
        self.stdout.write(self.style.SUCCESS(f"Demo data ready ({summary})."))
