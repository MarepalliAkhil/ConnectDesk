"""Open every page as every role, in a real browser, and report console errors, accessibility faults (axe)
and sideways scrolling at 390 pixels.

    pip install -r scripts/requirements-screens.txt
    python -m playwright install chromium
    python scripts/route_check.py                     the app must run on http://localhost:5173
    python scripts/route_check.py --roles agent --widths 390

Start the backend and frontend first, with the demo seeded and DEMO_MODE on. The pages come from
shared/policy.json: each role opens the ones its role may open, and a visitor the public ones. Pages with an
id (/tickets/:id) open a real record of the demo. axe-core is read from frontend/node_modules. Exit code 1
when anything was found.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("Install the tools first: pip install -r scripts/requirements-screens.txt")

ROOT = Path(__file__).resolve().parent.parent
POLICY = json.loads((ROOT / "shared" / "policy.json").read_text(encoding="utf-8"))
AXE = ROOT / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
ROLES = ["visitor", "admin", "supervisor", "agent", "sales_rep", "viewer"]
# Public pages that are not in policy.json's routes (it lists signed-in pages and a few public ones).
PUBLIC = ["/", "/login", "/forgot-password", "/contact", "/terms", "/privacy", "/widget"]
# Where a record id comes from: (API list, field).
IDS = {
    "/tickets/:id": ("/api/tickets", "id"),
    "/inbox/:id": ("/api/inbox", "id"),
    "/contacts/:id": ("/api/contacts", "id"),
    "/leads/:id": ("/api/leads", "id"),
    "/campaigns/:id": ("/api/campaigns", "id"),
    "/kb/:id": ("/api/kb", "id"),
    "/qa/:id": ("/api/qa/reviews", "id"),
    "/help/:slug": ("/api/public/help", "slug"),
}
# Messages that are not faults of a page: none so far. Add a pattern here only with a reason.
IGNORED: list[re.Pattern] = []


def allowed(route: str, role: str) -> bool:
    roles = POLICY["routes"][route]["roles"]
    if role == "visitor":
        return "any" in roles
    return "any" in roles or "authenticated" in roles or role in roles


def main() -> int:
    parser = argparse.ArgumentParser(description="Console errors, axe and 390 px on every page.")
    parser.add_argument("--base", default="http://localhost:5173")
    parser.add_argument("--roles", default=",".join(ROLES))
    parser.add_argument("--widths", default="1280,390")
    args = parser.parse_args()
    if not AXE.exists():
        sys.exit("Run npm ci in frontend first: axe-core is read from frontend/node_modules.")
    base, widths = args.base.rstrip("/"), [int(w) for w in args.widths.split(",")]
    problems, pages = [], 0
    with sync_playwright() as p:
        # PLAYWRIGHT_CHROME: use an installed Chrome instead of Playwright's own (optional).
        chrome = os.environ.get("PLAYWRIGHT_CHROME") or None
        browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"] if chrome else [])
        for role in [r.strip() for r in args.roles.split(",") if r.strip()]:
            for width in widths:
                ctx = browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
                page = ctx.new_page()
                page.set_default_timeout(20_000)
                errors: list[str] = []
                page.on("console", lambda m, errors=errors: m.type == "error" and errors.append(m.text))
                page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                if role != "visitor":
                    label = {
                        a["role"]: a["label"]
                        for a in page.request.get(f"{base}/api/demo/config").json()["accounts"]
                    }
                    page.goto(f"{base}/login")
                    page.get_by_role(
                        "button", name=re.compile(f"^Continue as {re.escape(label[role])}")
                    ).click()
                    page.wait_for_url("**/dashboard")
                routes = [r for r in POLICY["routes"] if allowed(r, role)]
                routes += PUBLIC if role == "visitor" else []
                for route in routes:
                    path = route
                    if route in IDS:
                        url, field = IDS[route]
                        found = page.request.get(f"{base}{url}")
                        rows = found.json().get("results", []) if found.ok else []
                        if not rows:
                            continue
                        path = re.sub(r":\w+", str(rows[0][field]), route)
                    errors.clear()
                    page.goto(f"{base}{path}")
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(400)
                    pages += 1
                    where = f"{role} {width}px {path}"
                    for text in errors:
                        if not any(p.search(text) for p in IGNORED):
                            problems.append(f"{where}: console: {text[:160]}")
                    if width <= 400:
                        extra = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                        if extra > 0:
                            problems.append(f"{where}: scrolls sideways by {extra}px")
                    page.add_script_tag(path=str(AXE))
                    found = page.evaluate(
                        "async () => (await axe.run(document, {runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa']}))"
                        ".violations.map(v => v.id + ' (' + v.nodes.length + ')')"
                    )
                    problems += [f"{where}: axe: {v}" for v in found]
                print(f"{role:<10} {width:>4}px  {len(routes)} pages", flush=True)
                ctx.close()
        browser.close()
    print(f"\n{pages} pages opened, {len(problems)} problems.")
    for line in problems:
        print(" ", line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
