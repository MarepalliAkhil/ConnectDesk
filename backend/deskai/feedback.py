"""The suggestion log behind the acceptance rates. It keeps the feature, the kind, the record and the
outcome; never the suggested text."""

from django.utils import timezone

from .models import Suggestion, SuggestionStatus


def shown(user, feature: str, kind: str, target: str, source: str) -> Suggestion:
    return Suggestion.objects.for_org(user.org).create(
        feature=feature, kind=kind[:30], user=user, target=str(target)[:64], source=source
    )


def record(user, feature: str, kind: str, target: str, source: str, *, accepted: bool) -> Suggestion:
    status = SuggestionStatus.ACCEPTED if accepted else SuggestionStatus.DISMISSED
    return Suggestion.objects.for_org(user.org).create(
        feature=feature,
        kind=kind[:30],
        user=user,
        target=str(target)[:64],
        source=source,
        status=status,
        decided_at=timezone.now(),
    )


def decide(user, suggestion_id, accepted: bool) -> Suggestion | None:
    row = Suggestion.objects.for_org(user.org).filter(pk=suggestion_id, user=user).first()
    if row is None:
        return None
    if row.status == SuggestionStatus.SHOWN:
        row.status = SuggestionStatus.ACCEPTED if accepted else SuggestionStatus.DISMISSED
        row.decided_at = timezone.now()
        row.save(update_fields=["status", "decided_at"])
    return row


def shown_once(user, feature: str, kind: str, target, source: str) -> Suggestion:
    """The same suggestion shown again within six hours counts once."""
    from datetime import timedelta

    row = (
        Suggestion.objects.for_org(user.org)
        .filter(
            user=user,
            feature=feature,
            kind=kind,
            target=str(target)[:64],
            created_at__gte=timezone.now() - timedelta(hours=6),
        )
        .first()
    )
    return row or shown(user, feature, kind, str(target), source)
