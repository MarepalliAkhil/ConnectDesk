"""Phone numbers for people who may not see them in full (scope phones.full in shared/policy.json)."""

import re

from .policy import in_scope


def mask_phone(number: str) -> str:
    digits = re.sub(r"\D", "", number or "")
    return f"•••••• {digits[-4:]}" if len(digits) >= 4 else ("••••" if number else "")


def phone_for(user, number: str) -> str:
    return number if in_scope(user, "phones.full") else mask_phone(number)


def sees_numbers(user) -> bool:
    return in_scope(user, "phones.full")
