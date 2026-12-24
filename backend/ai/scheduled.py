from datetime import timedelta


def nightly(now) -> dict:
    """Old cards and conversations go; the call log (hashes and counts) stays for the usage page."""
    from .models import AIMemory, AIProposal

    month_ago = now - timedelta(days=30)
    cards, _ = AIProposal.everything.filter(created_at__lt=month_ago).delete()
    memories, _ = AIMemory.everything.filter(updated_at__lt=month_ago).delete()
    return {"old_cards_deleted": cards, "old_conversations_deleted": memories}
