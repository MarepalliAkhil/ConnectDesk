def nightly(now) -> dict:
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

    expired, _ = OutstandingToken.objects.filter(expires_at__lt=now).delete()
    return {"expired_tokens_deleted": expired}
