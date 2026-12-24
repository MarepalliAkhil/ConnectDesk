"""The phone menu ("Press 1 for Billing"), as data:

    {"start": "main", "menus": {"main": {"prompt": "Welcome ...", "options": [
        {"digit": "1", "label": "Billing", "action": "queue", "team": "<id>"},
        {"digit": "2", "label": "Opening hours", "action": "message", "text": "We are open ..."},
        {"digit": "3", "label": "More", "action": "menu", "menu": "more"},
        {"digit": "9", "label": "Leave a message", "action": "voicemail", "team": "<id>"}]}}}

`check` accepts only a tree: every option leads somewhere, no menu leads back to itself, and none is left
over or reached twice. A caller can therefore never go round in circles."""

import re

ACTIONS = ("queue", "message", "voicemail", "menu")
MENU_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,38}$")
MAX_MENUS = 20
DIGITS = "1234567890"


def _text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def check(tree, team_ids: set[str]) -> tuple[dict, list[dict]]:
    """(the cleaned tree, problems). A problem is {"menu", "digit", "message"}; an empty list means valid."""
    problems: list[dict] = []

    def problem(message, menu="", digit=""):
        problems.append({"menu": menu, "digit": digit, "message": message})

    if not isinstance(tree, dict) or not isinstance(tree.get("menus"), dict):
        return {}, [{"menu": "", "digit": "", "message": "This is not a menu."}]
    menus, clean = tree["menus"], {}
    start = str(tree.get("start") or "")
    if start not in menus:
        problem("Choose the first menu.")
    if len(menus) > MAX_MENUS:
        problem(f"Use at most {MAX_MENUS} menus.")
    for key, menu in menus.items():
        options = menu.get("options") if isinstance(menu, dict) else None
        if not MENU_ID.match(key) or not isinstance(options, list):
            problem("This menu cannot be read.", key)
            continue
        prompt, out, seen = _text(menu.get("prompt"), 300), [], set()
        if not prompt:
            problem("Write what the caller hears.", key)
        if not options:
            problem("Add at least one option.", key)
        for option in options[:10]:
            option = option if isinstance(option, dict) else {}
            digit, action = str(option.get("digit") or ""), option.get("action")
            row = {"digit": digit, "label": _text(option.get("label"), 60), "action": action}
            if digit not in DIGITS or len(digit) != 1:
                problem("Choose a key from 0 to 9.", key, digit)
            elif digit in seen:
                problem(f"Key {digit} is used twice.", key, digit)
            seen.add(digit)
            if not row["label"]:
                problem(f"Give key {digit} a name.", key, digit)
            if action in ("queue", "voicemail"):
                row["team"] = str(option.get("team") or "")
                if row["team"] not in team_ids:
                    problem(f"Key {digit} needs a team.", key, digit)
            elif action == "message":
                row["text"] = _text(option.get("text"), 500)
                if not row["text"]:
                    problem(f"Write the message of key {digit}.", key, digit)
            elif action == "menu":
                row["menu"] = str(option.get("menu") or "")
                if row["menu"] not in menus:
                    problem(f"Key {digit} leads to a menu that does not exist.", key, digit)
            else:
                problem(f"Key {digit} leads nowhere. Choose what it does.", key, digit)
            out.append(row)
        clean[key] = {"prompt": prompt, "options": out}
    if start in clean:
        _check_tree(start, clean, problem)
    return {"start": start, "menus": clean}, problems


def _check_tree(start: str, menus: dict, problem) -> None:
    reached: set[str] = set()

    def walk(key: str, above: tuple[str, ...]):
        reached.add(key)
        for option in menus[key]["options"]:
            target = option.get("menu")
            if option["action"] != "menu" or target not in menus:
                continue
            if target in (*above, key):
                problem(f"Key {option['digit']} leads back to a menu above it: a loop.", key, option["digit"])
            elif target in reached:
                problem(
                    f"Key {option['digit']} leads to a menu another key already uses.", key, option["digit"]
                )
            else:
                walk(target, (*above, key))

    walk(start, ())
    for key in menus:
        if key not in reached:
            problem("No key leads to this menu.", key)


def option_for(tree: dict, menu: str, digit: str) -> dict | None:
    options = tree.get("menus", {}).get(menu, {}).get("options", [])
    return next((o for o in options if o["digit"] == digit), None)


def default_tree(teams) -> dict:
    """ "Press 1 for Support, 2 for Billing, 3 for Sales": one key per team."""
    options = [
        {"digit": str(i), "label": team.name, "action": "queue", "team": str(team.pk)}
        for i, team in enumerate(list(teams)[:9], start=1)
    ]
    spoken = ", ".join(f"{o['digit']} for {o['label']}" for o in options)
    return {"start": "main", "menus": {"main": {"prompt": f"Welcome. Press {spoken}.", "options": options}}}
