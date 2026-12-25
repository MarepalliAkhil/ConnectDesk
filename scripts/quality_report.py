"""Measure the project and write shared/quality.json, which the For recruiters page shows.

    python scripts/quality_report.py              everything (a few minutes)
    python scripts/quality_report.py --no-evals   only the test counts

Run it with the backend's virtual environment active, Postgres running and the demo seeded
(python manage.py seed_demo), because the evaluations run as the demo accounts. Nothing on the page is typed
by hand: every number comes from a run of this script, with the date of that run. A part that fails keeps
its old numbers and the script exits with code 1.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
TARGET = ROOT / "shared" / "quality.json"
EVALS = ROOT / "docs" / "AI_EVALS.json"


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def run(cmd: list[str], cwd: Path) -> int:
    print("$", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=cwd, check=False).returncode  # noqa: S603 - our own fixed commands


def backend_tests() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "pytest.xml"
        code = run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}"], BACKEND
        )
        if not report.exists():
            raise RuntimeError("pytest wrote no report")
        root = ET.parse(report).getroot()  # noqa: S314 - the report pytest just wrote
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    total = int(suite.get("tests", 0))
    failed = int(suite.get("failures", 0)) + int(suite.get("errors", 0))
    skipped = int(suite.get("skipped", 0))
    files = len(list((BACKEND / "tests").glob("test_*.py")))
    return {
        "tests": total,
        "passed": total - failed - skipped,
        "failed": failed,
        "files": files,
        "ok": code == 0,
    }


def frontend_tests() -> dict:
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        raise RuntimeError("npx was not found: install Node 22")
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "vitest.json"
        code = run([npx, "vitest", "run", "--reporter=json", f"--outputFile={report}"], FRONTEND)
        data = json.loads(report.read_text(encoding="utf-8"))
    files = len(data.get("testResults", []))
    return {
        "tests": data["numTotalTests"],
        "passed": data["numPassedTests"],
        "failed": data["numFailedTests"],
        "files": files,
        "ok": code == 0,
    }


def evaluations() -> dict:
    code = run([sys.executable, "manage.py", "run_ai_evals"], BACKEND)
    if code != 0 or not EVALS.exists():
        raise RuntimeError("run_ai_evals failed (is the demo seeded?)")
    return json.loads(EVALS.read_text(encoding="utf-8"))


def policy_counts() -> dict:
    policy = json.loads((ROOT / "shared" / "policy.json").read_text(encoding="utf-8"))
    return {"actions": len(policy["actions"]), "routes": len(policy["routes"])}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-backend", action="store_true")
    parser.add_argument("--no-frontend", action="store_true")
    parser.add_argument("--no-evals", action="store_true")
    args = parser.parse_args()
    old = json.loads(TARGET.read_text(encoding="utf-8")) if TARGET.exists() else {}
    out = {**old, "policy": policy_counts()}
    problems = []
    parts = [
        ("backend", backend_tests, args.no_backend),
        ("frontend", frontend_tests, args.no_frontend),
        ("evals", evaluations, args.no_evals),
    ]
    os.environ.setdefault("PYTHONUTF8", "1")
    for name, measure, skip in parts:
        if skip:
            continue
        try:
            out[name] = {**measure(), "measured_at": now()}
            if out[name].get("ok") is False:
                problems.append(f"{name}: some tests failed")
        except Exception as exc:  # noqa: BLE001 - report it and keep the old numbers
            problems.append(f"{name}: {exc}")
    out["generated_at"] = now()
    TARGET.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET.relative_to(ROOT)}")
    for p in problems:
        print("Problem:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
