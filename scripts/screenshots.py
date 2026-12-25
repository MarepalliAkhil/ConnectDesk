"""Screenshots of the main screens, one role at a time, for the For recruiters page.

    pip install -r scripts/requirements-screens.txt
    python -m playwright install chromium
    python scripts/screenshots.py                       the app must run on http://localhost:5173
    python scripts/screenshots.py --base http://localhost:5173 --only ticket,qa

Start the backend and frontend first, each in its own window (README), with the demo seeded and DEMO_MODE
on, and wait until both are ready. The script signs in with the one-click demo buttons, makes one
simulated call and one sales call (the demo resets every night), and writes each of shared/screens.json's
"shots" to frontend/public/screens/<key>.webp (1280 pixels wide) and <key>-640.webp, for the For
recruiters page. It also writes every shot, and the extra "docs" ones, to docs/screenshots/<key>.webp
with a README.md that shows them all. Only demo data appears: invented businesses, people and numbers.
Nothing is typed into a real system and no secret is needed.
"""

import argparse
import io
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

try:
    from PIL import Image
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("Install the tools first: pip install -r scripts/requirements-screens.txt")

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "frontend" / "public" / "screens"
DOCS = ROOT / "docs" / "screenshots"
_LIST = json.loads((ROOT / "shared" / "screens.json").read_text(encoding="utf-8"))
SHOTS, DOC_SHOTS = _LIST["shots"], _LIST["docs"]
PAGE_KEYS = {s["key"] for s in SHOTS}
WIDTH, HEIGHT = 1280, 800


class Shooter:
    def __init__(self, browser, base: str, only: set[str]):
        self.browser, self.base, self.only, self.made = browser, base.rstrip("/"), only, []
        self.labels = {}

    def page(self, role: str | None):
        ctx = self.browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT},
            timezone_id="Asia/Kolkata",
            locale="en-IN",
            reduced_motion="reduce",
        )
        page = ctx.new_page()
        page.set_default_timeout(25_000)
        if role:
            if not self.labels:
                config = page.request.get(f"{self.base}/api/demo/config").json()
                if not config.get("demo_login"):
                    sys.exit(
                        "The demo buttons are off: set DEMO_MODE=true in backend/.env and seed the demo."
                    )
                self.labels = {a["role"]: a["label"] for a in config["accounts"]}
            page.goto(f"{self.base}/login")
            page.get_by_role(
                "button", name=re.compile(f"^Continue as {re.escape(self.labels[role])}")
            ).click()
            page.wait_for_url("**/dashboard")
        return page

    def wanted(self, key: str) -> bool:
        return not self.only or key in self.only

    def save(self, page, key: str) -> None:
        if not self.wanted(key):
            return
        page.wait_for_timeout(700)  # let charts and counters settle
        png = page.screenshot(type="png")
        image = Image.open(io.BytesIO(png)).convert("RGB")
        DOCS.mkdir(parents=True, exist_ok=True)
        image.save(DOCS / f"{key}.webp", "WEBP", quality=82, method=6)
        if key in PAGE_KEYS:
            OUT.mkdir(parents=True, exist_ok=True)
            image.save(OUT / f"{key}.webp", "WEBP", quality=78, method=6)
            image.resize((640, round(640 * image.height / image.width)), Image.LANCZOS).save(
                OUT / f"{key}-640.webp", "WEBP", quality=80, method=6
            )
        self.made.append(key)
        print(f"  {key}.webp", flush=True)

    @staticmethod
    def top(page, locator, offset: int = 90) -> None:
        """Scroll so that this element starts near the top of the window."""
        locator.scroll_into_view_if_needed()
        page.evaluate("(y) => window.scrollBy(0, y)", locator.bounding_box()["y"] - offset)

    # ------------------------------------------------------------ the story: a call, assisted, watched
    def story(self) -> None:
        if not any(self.wanted(k) for k in ("story-ring", "story-assist", "story-wallboard")):
            return
        agent, boss = self.page("agent"), self.page("supervisor")
        agent.get_by_label("My state").select_option("available")
        agent.wait_for_timeout(500)
        boss.goto(f"{self.base}/wallboard")
        boss.get_by_role("button", name="Simulate incoming call").click()
        boss.get_by_label("Keys pressed in the menu").select_option(index=1)
        boss.get_by_role("button", name="Start the call").click()
        phone = agent.get_by_role("region", name="Phone")
        phone.get_by_text("Incoming call").wait_for()
        self.save(agent, "story-ring")
        phone.get_by_role("button", name="Accept").click()
        phone.get_by_role("region", name="Desk AI during the call").wait_for()
        agent.wait_for_timeout(16_000)  # a few lines of the sample transcript
        self.save(agent, "story-assist")
        boss.goto(f"{self.base}/wallboard")
        boss.get_by_text("Calls waiting").first.wait_for()
        self.save(boss, "story-wallboard")
        phone.get_by_role("button", name="End call").click()
        suggestion = phone.get_by_role("group", name="Suggested wrap-up")
        suggestion.get_by_role("button", name="Use suggestion").click()
        phone.get_by_role("button", name="Save and finish").click()
        phone.get_by_text("Call saved").wait_for()
        agent.get_by_label("My state").select_option("offline")
        agent.context.close()
        boss.context.close()

    # ------------------------------------------------------------ one screen each
    def ticket(self) -> None:
        if not self.wanted("ticket"):
            return
        page = self.page("agent")
        tickets = page.evaluate(
            "async () => (await (await fetch('/api/tickets?page_size=50')).json()).results"
        )
        open_ = [t for t in tickets if t["status"] not in ("resolved", "closed")]
        pick = next((t for t in open_ if "router" in t["subject"].lower()), open_[0])
        page.goto(f"{self.base}/tickets/{pick['id']}")
        panel = page.get_by_role("region", name="Desk AI assist")
        panel.get_by_role("list", name="Suggested replies").wait_for()
        self.top(page, panel)
        self.save(page, "ticket")
        page.context.close()

    def calls(self) -> None:
        if not self.wanted("calls"):
            return
        page = self.page("admin")
        page.goto(f"{self.base}/settings/calls")
        page.get_by_role("tree").wait_for()
        page.get_by_text("Longest wait").first.wait_for()
        self.save(page, "calls")
        page.context.close()

    def dialer(self) -> None:
        if not self.wanted("dialer"):
            return
        page = self.page("sales_rep")
        page.goto(f"{self.base}/calling")
        page.get_by_role("button", name="Start calling").first.click()
        page.get_by_text("Script").first.wait_for()
        page.get_by_test_id("talk-time").wait_for(timeout=90_000)
        page.wait_for_timeout(15_000)  # the running summary has a few lines by then
        self.save(page, "dialer")
        page.get_by_role("button", name="End call").click()
        page.get_by_role("radio", name="Interested", exact=True).check(force=True)
        page.get_by_role("button", name="Save outcome").click()
        page.get_by_role("button", name="Stop calling").click()
        page.context.close()

    def qa(self) -> None:
        if not self.wanted("qa"):
            return
        page = self.page("supervisor")
        page.goto(f"{self.base}/qa")
        page.get_by_role("table").first.get_by_role("link").first.click()
        page.get_by_text("Transcript").wait_for()
        self.save(page, "qa")
        page.context.close()

    def insights(self) -> None:
        if not self.wanted("insights"):
            return
        page = self.page("supervisor")
        page.goto(f"{self.base}/insights")
        page.get_by_text(re.compile("Spike")).first.wait_for()
        page.wait_for_timeout(1_200)
        self.save(page, "insights")
        page.context.close()

    # ------------------------------------------------------------ the extra screens for docs/screenshots
    def inbox(self) -> None:
        if not self.wanted("inbox"):
            return
        page = self.page("agent")
        page.goto(f"{self.base}/inbox")
        page.get_by_role("group", name="Views").wait_for()
        page.locator("main a[href^='/inbox/']").first.wait_for()
        self.save(page, "inbox")
        page.context.close()

    def triage(self) -> None:
        if not self.wanted("triage"):
            return
        page = self.page("supervisor")
        page.goto(f"{self.base}/triage")
        page.get_by_role("list", name="Triage queue").wait_for()
        page.wait_for_timeout(600)
        self.save(page, "triage")
        page.context.close()

    def knowledge_base(self) -> None:
        if not self.wanted("knowledge-base"):
            return
        page = self.page("agent")
        page.goto(f"{self.base}/kb")
        page.get_by_role("list", name="Articles").wait_for()
        self.save(page, "knowledge-base")
        page.context.close()

    def lead(self) -> None:
        if not self.wanted("lead"):
            return
        page = self.page("sales_rep")
        lead = page.evaluate(
            "async () => { const r = await (await fetch('/api/leads?sort=score')).json();"
            " for (const l of r.results) { const d = await (await fetch('/api/leads/' + l.id)).json();"
            " if (d.attempts.length && !['converted', 'lost'].includes(d.stage)"
            " && d.score_reasons.length > 2)"
            " return l.id } return r.results[0].id }"
        )
        page.goto(f"{self.base}/leads/{lead}")
        reasons = page.get_by_role("list", name="Why this score")
        reasons.wait_for()
        self.top(page, page.get_by_role("heading", name="Details"), offset=110)
        self.save(page, "lead")
        page.context.close()

    def desk_ai_settings(self) -> None:
        if not self.wanted("desk-ai-settings"):
            return
        page = self.page("admin")
        page.goto(f"{self.base}/settings/ai-desk")
        page.get_by_text("Triage categories").wait_for()
        self.save(page, "desk-ai-settings")
        page.context.close()

    def help(self) -> None:
        if not self.wanted("help"):
            return
        page = self.page(None)
        page.goto(f"{self.base}/help")
        page.get_by_role("list", name="Help articles").wait_for()
        self.save(page, "help")
        page.context.close()


ROLE_NAMES = {
    "agent": "Support agent",
    "supervisor": "Supervisor",
    "sales_rep": "Sales rep",
    "admin": "Admin",
    "visitor": "Visitor",
}


def write_readme() -> None:
    lines = [
        "# Screenshots",
        "",
        "Made by `scripts/screenshots.py` from the running app with the demo data.",
        "Every business, person and number is invented. Telephony is simulated (no call reaches",
        "a phone line) and the AI features use the fake provider by default, so no text leaves the server.",
        "",
    ]
    for s in SHOTS + DOC_SHOTS:
        if (DOCS / f"{s['key']}.webp").exists():
            lines += [f"## {s['caption']}", "", f"Role: {ROLE_NAMES.get(s['role'], s['role'])}", ""]
            lines += [f"![{s['alt']}]({s['key']}.webp)", ""]
    (DOCS / "README.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def check_servers(base: str) -> None:
    """Stops with a plain message, not a browser error, when the app or its API is not running yet."""
    base = base.rstrip("/")
    if not base.startswith(("http://", "https://")):
        sys.exit(f"--base must start with http:// or https://, not {base}")
    try:
        urllib.request.urlopen(f"{base}/", timeout=10).close()  # noqa: S310 (http or https, checked above)
    except (urllib.error.URLError, OSError):
        sys.exit(
            f"Nothing answers at {base}. Start the frontend in its own window first and wait for 'ready':\n"
            "    cd frontend\n    npm run dev"
        )
    try:
        with urllib.request.urlopen(f"{base}/api/demo/config", timeout=10) as answer:  # noqa: S310
            json.loads(answer.read())
    except (urllib.error.URLError, OSError, ValueError):
        sys.exit(
            "The frontend is running but the backend is not. Start it in its own window first:\n"
            "    cd backend\n    .venv\\Scripts\\activate\n    python manage.py runserver"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Screenshots for the For recruiters page.")
    parser.add_argument("--base", default="http://localhost:5173")
    parser.add_argument("--only", default="", help="Comma-separated keys from shared/screens.json.")
    args = parser.parse_args()
    only = {k.strip() for k in args.only.split(",") if k.strip()}
    unknown = only - {s["key"] for s in SHOTS + DOC_SHOTS}
    if unknown:
        sys.exit(f"Unknown shots: {', '.join(sorted(unknown))}")
    check_servers(args.base)
    with sync_playwright() as p:
        # PLAYWRIGHT_CHROME: use an installed Chrome instead of Playwright's own (optional).
        chrome = os.environ.get("PLAYWRIGHT_CHROME") or None
        browser = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"] if chrome else [])
        shooter = Shooter(browser, args.base, only)
        steps = [shooter.story, shooter.ticket, shooter.calls, shooter.dialer, shooter.qa, shooter.insights]
        steps += [shooter.help, shooter.inbox, shooter.triage, shooter.knowledge_base, shooter.lead]
        steps += [shooter.desk_ai_settings]
        for step in steps:
            step()
        browser.close()
    # docs/screenshots always holds what the page shows, even for shots this run did not retake.
    DOCS.mkdir(parents=True, exist_ok=True)
    for s in SHOTS:
        if (OUT / f"{s['key']}.webp").exists() and s["key"] not in shooter.made:
            shutil.copyfile(OUT / f"{s['key']}.webp", DOCS / f"{s['key']}.webp")
    write_readme()
    missing = [s["key"] for s in SHOTS if not (OUT / f"{s['key']}.webp").exists()]
    missing += [s["key"] for s in DOC_SHOTS if not (DOCS / f"{s['key']}.webp").exists()]
    print(f"Made {len(shooter.made)} shots; docs/screenshots/README.md shows them all.")
    if missing:
        print("Missing:", ", ".join(missing))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
