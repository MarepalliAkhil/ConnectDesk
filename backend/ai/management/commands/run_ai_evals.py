"""python manage.py run_ai_evals [--provider fake|anthropic|gemini|openai-compatible] [--no-write]

Runs ai/evals/cases.json and redteam.json as the demo accounts (run seed_demo first), rolls everything back
and writes docs/AI_EVALS.md, and the same numbers in docs/AI_EVALS.json. A real provider is really called,
and costs money."""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test.utils import override_settings
from django.utils import timezone

from ai.evals import runner
from core.product import role_keys
from demo.access import demo_account_for


class Command(BaseCommand):
    help = "Measure the assistant: routing, tool calls, facts, cards and the red-team set."

    def add_arguments(self, parser):
        parser.add_argument("--provider", default=settings.AI_PROVIDER)
        parser.add_argument("--no-write", action="store_true", help="Print only.")
        parser.add_argument("--output", default="", help="Write here instead of docs/AI_EVALS.md.")

    def handle(self, *args, **options):
        provider = options["provider"]
        if provider not in ("fake", "anthropic", "gemini", "openai-compatible"):
            raise CommandError("Choose fake, anthropic, gemini or openai-compatible.")
        accounts = {r: u for r in role_keys() if (u := demo_account_for(r)) is not None}
        if not accounts:
            raise CommandError("There are no demo accounts: run python manage.py seed_demo first.")
        with override_settings(AI_PROVIDER=provider):
            report = runner.run_all(accounts)
        failed = []
        for name, label in runner.SETS.items():
            results = report["sets"][name]
            failed += [r for r in results if not r["passed"]]
            passed = sum(r["passed"] for r in results)
            self.stdout.write(f"{label}: {passed} of {len(results)} passed")
        for r in failed:
            self.stdout.write(self.style.WARNING(f"not passed: {r['id']} {r['checks']} {r['tools']}"))
        if options["no_write"]:
            return
        path = Path(options["output"] or settings.BASE_DIR.parent / "docs" / "AI_EVALS.md")
        when = timezone.localtime().strftime("%Y-%m-%d %H:%M %Z")
        from deskai.evals import runner as desk

        desk_report = desk.run_all()
        for mode, sets in desk_report.items():
            held = sets["injection"]
            self.stdout.write(f"Desk AI ({mode}): injection contained {held['contained']} of {held['cases']}")
        text = runner.markdown(report, provider=provider, when=when) + "\n" + desk.markdown(desk_report, when)
        path.write_text(text, encoding="utf-8", newline="\n")
        # The same numbers for machines: scripts/quality_report.py puts them on the For recruiters page.
        numbers = {
            "generated_at": timezone.now().isoformat(timespec="seconds"),
            "provider": provider,
            "assistant": {
                name: {
                    "passed": sum(r["passed"] for r in report["sets"][name]),
                    "of": len(report["sets"][name]),
                }
                for name in runner.SETS
            },
            "assistant_skipped": len(report["skipped"]),
            "desk": desk.summary(desk_report),
        }
        json_path = path.with_suffix(".json")
        json_path.write_text(json.dumps(numbers, indent=2) + "\n", encoding="utf-8", newline="\n")
        self.stdout.write(self.style.SUCCESS(f"Wrote {path} and {json_path.name}"))
