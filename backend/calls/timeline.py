"""Calls in a contact's history that have no line in the inbox (contacts/services.py asks every module)."""

from .models import Call, CallStatus


def entries(user, contact, limit: int) -> list[dict]:
    from .views import visible_calls

    rows = visible_calls(user).filter(contact=contact, log=None, status=CallStatus.ENDED)
    out = []
    for call in Call.objects.for_org(user.org).filter(pk__in=rows.values("pk"))[:limit]:
        minutes = f"{call.talk_seconds // 60} min {call.talk_seconds % 60} s" if call.answered_at else ""
        about = call.get_disposition_display() if call.disposition else ""
        out.append(
            {
                "kind": "call",
                "id": str(call.pk),
                "title": f"{call.get_direction_display()} call: {call.get_result_display()}",
                "text": " · ".join(p for p in (minutes, about, call.notes) if p),
                "at": call.created_at,
                "link": "",
            }
        )
    return out
