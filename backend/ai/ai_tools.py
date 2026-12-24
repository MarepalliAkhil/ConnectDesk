"""The assistant's own tool: usage and cost, for the people who may open the settings page."""

from .tools import Tool, obj, register


def usage(ctx, args) -> dict:
    from datetime import timedelta

    from django.utils import timezone

    from core.product import get_product

    from .control import get_settings, month_spend
    from .models import AICall

    org = ctx.user.org
    turns = AICall.objects.for_org(org).filter(created_at__gte=timezone.now() - timedelta(hours=24)).count()
    spend, budget = month_spend(org), get_settings(org).monthly_budget
    currency = get_product().get("currency", "")
    return {
        "summary": f"{turns} questions in the last 24 hours. Estimated spend this month: {currency} "
        f"{spend:.2f} of a {budget:.2f} budget.",
        "data": {"turns_24h": turns, "month_spend": str(spend), "budget": str(budget)},
    }


register(
    Tool(
        "assistant_usage",
        "How much the assistant was used and its estimated cost. Use for: usage, spend, cost, budget.",
        obj({}),
        "ai.usage",
        ("admin",),
        handler=usage,
    )
)
