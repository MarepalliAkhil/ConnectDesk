"""The demo conversations are written with their tickets (tickets/demo_seed.py); this only counts them."""

from .models import Conversation


def count(org) -> int:
    return Conversation.objects.for_org(org).count()
