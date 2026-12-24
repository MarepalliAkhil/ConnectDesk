"""Canned responses: a text with placeholders, filled in for one conversation.

The values come from customers, so they are data and nothing else: each placeholder is replaced once, in a
single pass (a customer called "{ticket.number}" stays that), line breaks and control characters are
flattened so a name cannot add lines to an email, and "://" is broken up so it cannot add a link. HTML is
escaped where the text becomes HTML: in the email layout, and by React on the pages."""

import re

PLACEHOLDER = re.compile(r"\{([a-z_]+\.[a-z_]+)\}")

VALUES = {
    "contact.first_name": lambda c, t, u: c.contact.first_name,
    "contact.name": lambda c, t, u: c.contact.name,
    "ticket.number": lambda c, t, u: t.code if t else "",
    "ticket.subject": lambda c, t, u: t.subject if t else c.subject,
    "agent.first_name": lambda c, t, u: (u.full_name.split() or [""])[0],
    "business.name": lambda c, t, u: c.org.name,
}


def unknown_placeholders(body: str) -> list[str]:
    return sorted({name for name in PLACEHOLDER.findall(body) if name not in VALUES})


def plain(value: str) -> str:
    value = re.sub(r"[\x00-\x1f\x7f\u2028\u2029]+", " ", str(value or ""))
    return " ".join(value.replace("://", " ").split())


def fill(body: str, conversation, user) -> tuple[str, list[str]]:
    """The finished text, and the placeholders that had nothing to put in (a conversation with no ticket)."""
    from .services import ticket_of

    ticket, empty = ticket_of(conversation), []

    def value(match):
        name = match.group(1)
        if name not in VALUES:
            return match.group(0)
        text = plain(VALUES[name](conversation, ticket, user))
        if not text:
            empty.append(name)
        return text

    return PLACEHOLDER.sub(value, body), empty
