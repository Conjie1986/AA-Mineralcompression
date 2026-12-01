"""Settings you can override in your Alliance Auth local.py."""

from django.conf import settings

# Where the static data (ore names, volumes, reprocessing yields) is downloaded from.
COMPRESSION_SDE_URL = getattr(
    settings, "COMPRESSION_SDE_URL", "https://www.fuzzwork.co.uk/dump/latest/csv/"
)

# Market prices. Default: Jita 4-4 via Fuzzwork's aggregates API.
COMPRESSION_PRICE_URL = getattr(
    settings, "COMPRESSION_PRICE_URL", "https://market.fuzzwork.co.uk/aggregates/"
)
# A station ID (Jita 4-4 = 60003760) or a region ID (The Forge = 10000002).
COMPRESSION_PRICE_STATION_ID = getattr(settings, "COMPRESSION_PRICE_STATION_ID", 60003760)
# Which number to use as "the price": "percentile" (cheapest 5% average, resists
# manipulation), "min", "median" or "weightedAverage". Always taken from sell orders.
COMPRESSION_PRICE_FIELD = getattr(settings, "COMPRESSION_PRICE_FIELD", "percentile")
# Prices older than this many minutes are refreshed before a calculation.
COMPRESSION_PRICE_MAX_AGE_MINUTES = getattr(settings, "COMPRESSION_PRICE_MAX_AGE_MINUTES", 60)

# Defaults shown in the form.
COMPRESSION_DEFAULT_YIELD_PERCENT = getattr(settings, "COMPRESSION_DEFAULT_YIELD_PERCENT", 90.6)
COMPRESSION_DEFAULT_HAUL_ISK_PER_M3 = getattr(settings, "COMPRESSION_DEFAULT_HAUL_ISK_PER_M3", 0)

COMPRESSION_HTTP_TIMEOUT = getattr(settings, "COMPRESSION_HTTP_TIMEOUT", 60)
COMPRESSION_USER_AGENT = getattr(
    settings, "COMPRESSION_USER_AGENT", "aa-compression (Alliance Auth app)"
)
