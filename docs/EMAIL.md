# Email

Every email goes through `queue_email()` or `notify()` in `backend/notifications/services.py`. It is saved first, then sent; a failed one is retried later. People with the right role see them under **Email log**.

| `EMAIL_PROVIDER` | Use it for | Also set |
| --- | --- | --- |
| `console` (default) | Development. Nothing is sent; the message is printed in the server window | |
| `smtp` | Your PC, with a mailbox and an app password | `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` |
| `brevo` | Render. Its free plan blocks SMTP | `BREVO_API_KEY`, `EMAIL_FROM` (a sender Brevo has verified) |

Set the values in `backend\.env`, or in Render's Environment. Test with:

```
python manage.py send_test_email --to you@example.com
```

## Limits

`EMAIL_MAX_PER_RECIPIENT_PER_HOUR`, `EMAIL_MAX_PER_HOUR` and `EMAIL_DAILY_CAP` hold anything above them. While testing, set `EMAIL_ALLOWLIST` to your own address so nobody else gets a message by accident. Demo addresses never get email.

## Add an email

1. Add the kind to `TEMPLATES` in `notifications/templates.py`: its category and the text of its button.
2. Call `notify(user, org=..., kind="...", title="...", body="...", link="/...")`.

The layout, the colours and the name come from `shared/product.json`. If the text contains a private link, add the kind to `PRIVATE_KINDS` in `notifications/views.py`, so the Email log hides it.
