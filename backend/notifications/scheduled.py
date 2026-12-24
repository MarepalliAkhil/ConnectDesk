from datetime import timedelta


def tick(now) -> dict:
    from .delivery import retry_due
    from .quiet import send_digests

    return {"emails_retried": retry_due(now), "morning_summaries": send_digests(now)}


def nightly(now) -> dict:
    from .models import EmailOutbox

    old, _ = EmailOutbox.objects.filter(created_at__lt=now - timedelta(days=30)).delete()
    return {"old_emails_deleted": old}
