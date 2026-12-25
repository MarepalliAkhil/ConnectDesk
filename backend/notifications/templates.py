# ruff: noqa: E501  (inline e-mail HTML: table rows stay on one line each)
"""The official email layout: every email goes through `render()`.

One branded page (colours and name from shared/product.json) with the subject as its heading, the text, and
a button when the last line is a link. A module adds its kinds to TEMPLATES: which preference category it
belongs to, and what the button says. The text is escaped before it goes into the HTML.
"""

import html
from dataclasses import dataclass

from django.conf import settings

from core.product import get_product


@dataclass(frozen=True)
class Template:
    category: str  # notification preference key; "account" emails cannot be switched off
    button: str  # call-to-action label


# What a person can switch off on their profile. Account emails are not listed: they always go.
CATEGORIES = {
    "updates": "Updates about your work",
    "team": "People and roles in your organisation",
    "tickets": "Tickets assigned to you and their deadlines",
}

TEMPLATES: dict[str, Template] = {
    # Account (always sent)
    "welcome": Template("account", "Open the app"),
    "password_reset": Template("account", "Choose a new password"),
    "password_changed": Template("account", "Open your profile"),
    "invite": Template("account", "Accept the invite"),
    "test_email": Template("account", "Open the app"),
    "test_notification": Template("account", "Open the app"),
    "morning_summary": Template("account", "See your notifications"),
    "contact_message": Template("account", "Open the app"),
    # Organisation
    "role_changed": Template("team", "Open the app"),
    # Tickets
    "ticket_assigned": Template("tickets", "Open the ticket"),
    "sla_warning": Template("tickets", "Open the ticket"),
    "sla_breached": Template("tickets", "Open the ticket"),
    "callback_late": Template("tickets", "Open the callbacks"),
    "follow_up_due": Template("tickets", "Open your list"),
    "escalation_risk": Template("tickets", "Open the conversation"),
    "qa_final": Template("tickets", "Read the review"),
    "customer_replied": Template("tickets", "Read the message"),
    "chat_waiting": Template("tickets", "Open the chat"),
    # To customers, who have no account and no preferences
    "customer_reply": Template("customer", "Open the link"),
    "ticket_received": Template("customer", "Open the link"),
    "csat_survey": Template("customer", "Rate our help"),
    # Example module (docs/ADDING_A_MODULE.md)
    "note_shared": Template("updates", "Read the note"),
}
DEFAULT = Template("updates", "Open the app")


def template_for(kind: str) -> Template:
    return TEMPLATES.get(kind, DEFAULT)


def category_for(kind: str) -> str:
    return template_for(kind).category


def _paragraphs(text: str) -> str:
    blocks = [b.strip() for b in text.replace("\r\n", "\n").split("\n\n") if b.strip()]
    return "".join(
        f'<p style="margin:0 0 14px;line-height:1.55">{html.escape(b).replace(chr(10), "<br>")}</p>'
        for b in blocks
    )


def _split_link(body: str) -> tuple[str, str]:
    """The last line of an operation email is its link (see notify); pull it out for the button."""
    lines = body.rstrip().split("\n")
    last = lines[-1].strip() if lines else ""
    if last.startswith(("http://", "https://")) and " " not in last:
        return "\n".join(lines[:-1]).rstrip(), last
    return body.rstrip(), ""


def render(*, kind: str, subject: str, body: str) -> tuple[str, str]:
    """Return (plain text, html) for one email."""
    product = get_product()
    colors = product["colors"]
    tpl = template_for(kind)
    text_body, link = _split_link(body)
    footer = (
        f"You are getting this email from {product['name']}. "
        f"Change which emails you get on your profile: {settings.SITE_URL}/profile"
    )
    if tpl.category == "account":
        footer = (
            f"You are getting this account email from {product['name']}. "
            "If you did not expect it, you can ignore it."
        )
    elif tpl.category == "customer":
        footer = f"You are getting this email because you wrote to a business that uses {product['name']}."
    plain = text_body + (f"\n\n{tpl.button}: {link}" if link else "") + f"\n\n--\n{footer}\n"
    button = (
        f'<p style="margin:22px 0"><a href="{html.escape(link, quote=True)}" '
        f'style="background:{colors["primary"]};color:{colors["onPrimary"]};text-decoration:none;'
        f'padding:12px 20px;border-radius:10px;font-weight:600;display:inline-block">'
        f"{html.escape(tpl.button)}</a></p>"
        f'<p style="margin:0 0 14px;font-size:13px;color:{colors["muted"]}">Or paste this link: '
        f"{html.escape(link)}</p>"
        if link
        else ""
    )
    # Text, not an image: most mail apps block images until the reader allows them.
    logo = f'<strong style="font-size:18px;color:{colors["primaryStrong"]}">{html.escape(product["name"])}</strong>'
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{html.escape(subject)}</title></head>
<body style="margin:0;background:{colors["canvas"]};font-family:Segoe UI,Arial,sans-serif;color:{colors["ink"]}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:{colors["surface"]};border-radius:16px">
<tr><td style="padding:20px 28px;border-bottom:1px solid {colors["canvasDeep"]}">
{logo}
<span style="font-size:13px;color:{colors["muted"]}"> · {html.escape(product["tagline"])}</span></td></tr>
<tr><td style="padding:24px 28px">
<h1 style="font-size:20px;margin:0 0 16px">{html.escape(subject)}</h1>
{_paragraphs(text_body)}{button}
</td></tr>
<tr><td style="padding:16px 28px;border-top:1px solid {colors["canvasDeep"]};font-size:12px;color:{colors["muted"]}">
{html.escape(footer)}</td></tr>
</table></td></tr></table></body></html>"""
    return plain, page
