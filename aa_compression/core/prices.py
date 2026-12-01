"""Market prices from Fuzzwork's aggregates API (Jita 4-4 sell orders by default)."""

import logging
from datetime import timedelta

import requests
from django.utils import timezone

from .. import app_settings
from ..models import EveType

logger = logging.getLogger(__name__)
CHUNK = 200


def fetch_prices(type_ids):
    """Return {type_id: isk_per_unit} for the given ids. Missing/empty -> not in dict."""
    type_ids = sorted(set(type_ids))
    out = {}
    field = app_settings.COMPRESSION_PRICE_FIELD
    for start in range(0, len(type_ids), CHUNK):
        chunk = type_ids[start : start + CHUNK]
        resp = requests.get(
            app_settings.COMPRESSION_PRICE_URL,
            params={
                "station": app_settings.COMPRESSION_PRICE_STATION_ID,
                "types": ",".join(str(i) for i in chunk),
            },
            timeout=app_settings.COMPRESSION_HTTP_TIMEOUT,
            headers={"User-Agent": app_settings.COMPRESSION_USER_AGENT},
        )
        resp.raise_for_status()
        for key, data in resp.json().items():
            try:
                sell = data.get("sell") or {}
                value = float(sell.get(field) or 0)
                orders = int(float(sell.get("orderCount") or 0))
            except (TypeError, ValueError, AttributeError):
                continue
            if value > 0 and orders > 0:
                out[int(key)] = value
    return out


def update_prices(force=False):
    """Refresh stored prices for every ore/material. Returns how many were updated."""
    max_age = timedelta(minutes=app_settings.COMPRESSION_PRICE_MAX_AGE_MINUTES)
    qs = EveType.objects.filter(track_price=True)
    if not force:
        oldest = qs.order_by("price_updated").values_list("price_updated", flat=True).first()
        if oldest and timezone.now() - oldest < max_age:
            return 0
    ids = list(qs.values_list("id", flat=True))
    if not ids:
        return 0
    prices = fetch_prices(ids)
    now = timezone.now()
    types = list(qs)
    for eve_type in types:
        eve_type.price = prices.get(eve_type.id)
        eve_type.price_updated = now
    EveType.objects.bulk_update(types, ["price", "price_updated"], batch_size=500)
    logger.info("Updated prices for %s types (%s with market orders)", len(types), len(prices))
    return len(types)
