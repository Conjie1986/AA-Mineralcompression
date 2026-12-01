from celery import shared_task

from .core.prices import update_prices
from .core.sde import load_sde


@shared_task
def update_compression_prices():
    """Refresh market prices. Schedule hourly in CELERYBEAT_SCHEDULE."""
    return update_prices(force=True)


@shared_task
def update_compression_sde():
    """Reload ore yields from the SDE. Weekly is plenty (CCP rarely changes them)."""
    return load_sde()
