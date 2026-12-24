"""Sample transcripts. Nobody speaks in a simulated call, so there is nothing to write down: these lines are
invented, and every place that shows them says "sample transcript"."""

import random

SAMPLES = {
    "Support": [
        ("caller", "Hello, my connection keeps dropping since this morning."),
        ("agent", "I am sorry about that. Let me check the line for you."),
        ("caller", "It happens every ten minutes or so."),
        ("agent", "I can see it. I am resetting your line now, please wait a moment."),
        ("caller", "It looks better already. Thank you."),
    ],
    "Billing": [
        ("caller", "Hi, I think I was charged twice this month."),
        ("agent", "Let me look at your last two payments."),
        ("caller", "Both were on the fifth."),
        ("agent", "You are right. I am sending the second one back today."),
        ("caller", "Great, thanks for the help."),
    ],
    "Sales": [
        ("agent", "Hello, do you have two minutes to talk about your plan?"),
        ("caller", "Yes, but please be quick."),
        ("agent", "For the same price there is a faster plan now. Shall I send the details?"),
        ("caller", "Send them by email and I will have a look."),
        ("agent", "I will do that right away. Thank you for your time."),
    ],
}


def sample(team_name: str, talk_seconds: int, seed) -> list[dict]:
    """A few lines spread over the length of the call. Short calls get fewer."""
    lines = SAMPLES.get(team_name, SAMPLES["Support"])
    count = max(2, min(len(lines), talk_seconds // 8))
    jitter = random.Random(str(seed))  # noqa: S311 - the same call always reads the same
    step = max(1, talk_seconds // (count + 1))
    return [
        {"who": who, "text": text, "at": i * step + jitter.randint(0, max(0, step // 3))}
        for i, (who, text) in enumerate(lines[:count])
    ]
