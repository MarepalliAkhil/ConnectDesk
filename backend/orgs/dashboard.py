from core.policy import can

from .models import Membership


def widgets(user) -> dict:
    if not can(user, "members.list"):
        return {}
    people = Membership.objects.filter(org=user.org, is_active=True).count()
    return {"tiles": [{"key": "people", "label": "People", "value": people, "link": "/members"}]}
