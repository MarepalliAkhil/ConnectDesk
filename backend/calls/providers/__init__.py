"""Which telephony provider is used. Only the simulated one exists (docs/TELEPHONY.md)."""

from django.conf import settings

from .base import TelephonyProvider
from .simulated import SimulatedProvider

PROVIDERS: dict[str, type[TelephonyProvider]] = {"simulated": SimulatedProvider}


def get_provider() -> TelephonyProvider:
    return PROVIDERS[settings.TELEPHONY_PROVIDER]()
