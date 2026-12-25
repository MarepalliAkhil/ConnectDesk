"""What the card "Turn this into an article" does once an editor confirms it (deskai/actions.py)."""

from ai.tools import ToolDenied

from .models import Status, Visibility


def _execute(user, args, request):
    from tickets.models import Ticket

    from .services import editor, save_article

    if not editor(user):
        raise ToolDenied("Only an admin or supervisor can add articles.")
    ticket = Ticket.objects.for_org(user.org).filter(pk=args.get("ticket")).first()
    article = save_article(
        user,
        None,
        {
            "title": args["title"],
            "body": args["body"],
            "status": Status.DRAFT,
            "visibility": Visibility.INTERNAL,
            "source_ticket": ticket,
        },
        request,
    )
    return {
        "summary": f"Draft saved: {article.title}. Review it before you publish it.",
        "link": f"/kb/{article.pk}",
    }
