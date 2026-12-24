"""What the assistant can do with notes. Both tools go through notes/services.py, so the assistant can
never see or change more than the person could on the Notes page."""

from django.db.models import Q

from ai.tools import Tool, obj, register

from . import services

STOP = {
    "note",
    "notes",
    "find",
    "search",
    "show",
    "about",
    "the",
    "for",
    "what",
    "with",
    "from",
    "and",
    "our",
}


def find_notes(ctx, args) -> dict:
    words = [
        w for w in args.get("query", "").lower().replace("?", " ").split() if len(w) > 2 and w not in STOP
    ]
    match = Q()
    for word in words[:6]:
        match |= Q(title__icontains=word) | Q(body__icontains=word)
    notes = list(services.visible_notes(ctx.user).filter(match)[:5])
    if not notes:
        return {"summary": "I found no note about that.", "data": []}
    return {
        "summary": "Notes: " + "; ".join(n.title for n in notes) + ".",
        "data": [{"title": n.title, "text": n.body[:500], "pinned": n.pinned} for n in notes],
    }


def prepare_note(ctx, args) -> tuple[str, dict]:
    body = args.get("body", "")
    return f"Add a note titled “{args['title']}”?" + (f"\n\n{body}" if body else ""), args


def add_note(user, args, request=None) -> dict:
    note = services.create_note(user, title=args["title"], body=args.get("body", ""), request=request)
    return {"summary": f"Added “{note.title}”.", "link": "/notes"}


register(
    Tool(
        "find_notes",
        "Search the organisation's notes. Use for: notes, note, find, search.",
        obj({"query": {"type": "string", "maxLength": 200}}, ["query"]),
        "notes.read",
        ("workspace",),
        handler=find_notes,
    )
)
register(
    Tool(
        "add_note",
        "Prepare a new note for the person to confirm. Use for: write note, add note, create note, new note.",
        obj(
            {"title": {"type": "string", "maxLength": 160}, "body": {"type": "string", "maxLength": 4000}},
            ["title"],
        ),
        "notes.create",
        ("workspace",),
        kind="write",
        prepare=prepare_note,
        execute=add_note,
        intent=r"\b(write|add|create|new|save|make|note down)\b",
    )
)
