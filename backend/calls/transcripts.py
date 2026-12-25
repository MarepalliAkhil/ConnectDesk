# ruff: noqa: E501  (word lists and sample lines read best one per line)
"""Sample transcripts. Nobody speaks in a simulated call, so there is nothing to write down: these lines are
invented, and every place that shows them says "sample transcript"."""

import random

SAMPLES = {
    "Support": [
        [
            ("agent", "Hello, thank you for calling, my name is your support agent. How can I help?"),
            ("caller", "Hello, my connection keeps dropping since this morning."),
            (
                "agent",
                "I am sorry about that, I understand how annoying it is. Can you confirm your registered phone number?",
            ),
            ("caller", "Yes, it is the one I am calling from."),
            ("agent", "Thank you. I can see it. I am resetting your line now, please wait a moment."),
            ("caller", "It looks better already. Thank you."),
            ("agent", "Glad I could help. Is there anything else I can do for you?"),
        ],
        [
            ("caller", "My internet is not working again. This is the third time this week."),
            ("agent", "Let me check the line for you."),
            ("caller", "It happens every ten minutes or so. I am fed up."),
            ("agent", "I have raised a request for an engineer visit."),
            ("caller", "Fine. When will they come?"),
            ("agent", "You will receive a message with the time. Bye."),
        ],
        [
            ("agent", "Good morning, this is the support team."),
            ("caller", "Hi, the router shows a red light and nothing works."),
            ("agent", "I am sorry to hear that. For security, could you confirm the account holder's name?"),
            ("caller", "It is in my name."),
            ("agent", "Thanks. Please switch the router off, wait one minute, and switch it on again."),
            ("caller", "Okay, it is green now. Great, thanks for the help."),
            ("agent", "Have a good day."),
        ],
    ],
    "Billing": [
        [
            ("agent", "Hello, thanks for calling the billing team."),
            ("caller", "Hi, I think I was charged twice this month."),
            (
                "agent",
                "I understand, that must be worrying. Could you confirm the last four digits of your account?",
            ),
            ("caller", "Yes, I just told the menu."),
            (
                "agent",
                "Let me look at your last two payments. You are right. I am sending the second one back today.",
            ),
            ("caller", "Great, thanks for the help."),
            ("agent", "Is there anything else I can help with? Take care."),
        ],
        [
            ("caller", "Why is my bill so high this month? It is ridiculous."),
            ("agent", "Let me look at it."),
            ("caller", "Nobody told me the price would change."),
            ("agent", "The new plan started on the fifth. I will send you the details."),
            ("caller", "I am not happy about this."),
        ],
    ],
    "Sales": [
        [
            ("agent", "Hello, do you have two minutes to talk about your plan?"),
            ("caller", "Yes, but please be quick. How much does the faster plan cost?"),
            ("agent", "For a little more each month there is a faster plan now. Shall I send the details?"),
            ("caller", "Send them by email and I will have a look at the price."),
            ("agent", "I will do that right away. Thank you for your time."),
        ],
        [
            ("agent", "Hello, I am calling about the offer you asked for on our website."),
            ("caller", "Honestly it sounds too expensive for us right now."),
            ("agent", "I understand. What would you compare it with?"),
            ("caller", "We already have another provider, and we are under contract until March."),
            ("agent", "Thank you, I will note that and call before then."),
        ],
        [
            ("agent", "Hello, is this a good time to talk about the plan?"),
            ("caller", "Not now, I am busy right now. Call me later next week."),
            ("agent", "Of course. I will call you next week."),
            ("caller", "Fine, bye."),
        ],
        [
            ("agent", "Hello, you asked us about pricing for your cafe."),
            ("caller", "Yes. What is the price for twenty pieces?"),
            ("agent", "There is a business price for orders of that size. I can send a quote."),
            ("caller", "I need to discuss it with my partner first, it is not my decision alone."),
            ("agent", "Of course. I will send a short summary you can share. Thank you."),
        ],
        [
            ("agent", "Hello, I am calling from the team about your enquiry."),
            ("caller", "Yes, I am interested. What is the price, and can someone call me back tomorrow?"),
            ("agent", "Gladly. I will book a callback and send the price list."),
            ("caller", "Perfect, thank you."),
        ],
    ],
}


def sample(team_name: str, talk_seconds: int, seed) -> list[dict]:
    """A few lines spread over the length of the call. Short calls get fewer."""
    jitter = random.Random(str(seed))  # noqa: S311 - the same call always reads the same
    lines = jitter.choice(SAMPLES.get(team_name, SAMPLES["Support"]))
    count = max(2, min(len(lines), talk_seconds // 8))
    step = max(1, talk_seconds // (count + 1))
    return [
        {"who": who, "text": text, "at": i * step + jitter.randint(0, max(0, step // 3))}
        for i, (who, text) in enumerate(lines[:count])
    ]
