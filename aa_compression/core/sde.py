"""Load compressed ores, reprocessing yields and manufacturing blueprints from the EVE SDE.

Uses Fuzzwork's CSV conversion of the SDE (invTypes, invGroups, invTypeMaterials).
Only published "Compressed ..." items in the Asteroid category are kept, plus every
material they refine into. Old "Batch Compressed ..." items are skipped (not on market).
"""

import csv
import io
import logging
from pathlib import Path

import requests
from django.db import transaction

from .. import app_settings
from ..models import Blueprint, BlueprintMaterial, EveType, TypeMaterial

logger = logging.getLogger(__name__)

ASTEROID_CATEGORY_ID = 25
MANUFACTURING = 1
FILES = (
    "invGroups.csv",
    "invTypes.csv",
    "invTypeMaterials.csv",
    "industryActivityProducts.csv",
    "industryActivityMaterials.csv",
)


def _open_csv(source, filename):
    """Yield dict rows from a local folder or a base URL."""
    if source and Path(source).is_dir():
        path = Path(source) / filename
        with open(path, newline="", encoding="utf-8-sig") as fh:
            yield from csv.DictReader(fh)
        return
    base = (source or app_settings.COMPRESSION_SDE_URL).rstrip("/") + "/"
    url = base + filename
    logger.info("Downloading %s", url)
    resp = requests.get(
        url,
        timeout=app_settings.COMPRESSION_HTTP_TIMEOUT,
        headers={"User-Agent": app_settings.COMPRESSION_USER_AGENT},
    )
    resp.raise_for_status()
    resp.encoding = "utf-8-sig"
    yield from csv.DictReader(io.StringIO(resp.text))


def _f(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _i(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


@transaction.atomic
def load_sde(source=None, stdout=None):
    """Download/read the SDE and refresh EveType + TypeMaterial. Returns a summary dict."""

    def say(msg):
        logger.info(msg)
        if stdout:
            stdout.write(msg)

    asteroid_groups = {
        _i(r["groupID"])
        for r in _open_csv(source, "invGroups.csv")
        if _i(r.get("categoryID")) == ASTEROID_CATEGORY_ID
    }
    say(f"Asteroid groups: {len(asteroid_groups)}")

    all_types = {}
    ore_ids = set()
    for r in _open_csv(source, "invTypes.csv"):
        type_id = _i(r["typeID"])
        name = (r.get("typeName") or "").strip()
        all_types[type_id] = r
        if (
            _i(r.get("groupID")) in asteroid_groups
            and _i(r.get("published")) == 1
            and name.startswith("Compressed ")
        ):
            ore_ids.add(type_id)
    say(f"Compressed ores found: {len(ore_ids)}")
    if not ore_ids:
        raise RuntimeError("No compressed ores found - is the SDE source correct?")

    yields = {}
    for r in _open_csv(source, "invTypeMaterials.csv"):
        type_id = _i(r["typeID"])
        if type_id in ore_ids:
            yields.setdefault(type_id, {})[_i(r["materialTypeID"])] = _i(r["quantity"])

    material_ids = {m for mats in yields.values() for m in mats} | set(EveType.MINERAL_IDS)

    def published(type_id):
        r = all_types.get(type_id)
        return bool(r) and _i(r.get("published")) == 1

    # Manufacturing blueprints: blueprint -> (product, qty), blueprint -> {material: qty}
    bp_products = {}
    for r in _open_csv(source, "industryActivityProducts.csv"):
        if _i(r.get("activityID")) != MANUFACTURING:
            continue
        bp_id, product_id = _i(r["typeID"]), _i(r["productTypeID"])
        if published(bp_id) and published(product_id):
            bp_products[bp_id] = (product_id, max(1, _i(r.get("quantity"), 1)))
    bp_materials = {}
    for r in _open_csv(source, "industryActivityMaterials.csv"):
        if _i(r.get("activityID")) != MANUFACTURING:
            continue
        bp_id = _i(r["typeID"])
        if bp_id in bp_products and _i(r["materialTypeID"]) in all_types:
            bp_materials.setdefault(bp_id, {})[_i(r["materialTypeID"])] = _i(r["quantity"])
    bp_products = {bp: v for bp, v in bp_products.items() if bp in bp_materials}
    blueprint_type_ids = {p for p, _ in bp_products.values()} | {
        m for mats in bp_materials.values() for m in mats
    }
    say(f"Manufacturing blueprints: {len(bp_products)}")

    existing_enabled = dict(EveType.objects.values_list("id", "enabled"))
    keep_ids = ore_ids | material_ids | blueprint_type_ids
    priced_ids = ore_ids | material_ids
    existing = set(EveType.objects.values_list("id", flat=True))
    to_create, to_update = [], []
    for type_id in keep_ids:
        r = all_types.get(type_id)
        if not r:
            continue
        obj = EveType(
            id=type_id,
            name=r["typeName"].strip(),
            group_id=_i(r.get("groupID")),
            volume=_f(r.get("volume")),
            portion_size=max(1, _i(r.get("portionSize"), 1)),
            is_compressed_ore=type_id in ore_ids,
            track_price=type_id in priced_ids,
            enabled=existing_enabled.get(type_id, True),
        )
        (to_update if type_id in existing else to_create).append(obj)
    EveType.objects.bulk_create(to_create, batch_size=1000)
    EveType.objects.bulk_update(
        to_update,
        ["name", "group_id", "volume", "portion_size", "is_compressed_ore", "track_price", "enabled"],
        batch_size=1000,
    )
    # Things that are no longer compressed ores (or were removed) stop being suggested.
    EveType.objects.exclude(id__in=keep_ids).update(is_compressed_ore=False, track_price=False)

    TypeMaterial.objects.all().delete()
    TypeMaterial.objects.bulk_create(
        (
            TypeMaterial(eve_type_id=ore, material_id=mat, quantity=qty)
            for ore, mats in yields.items()
            for mat, qty in mats.items()
            if mat in all_types
        ),
        batch_size=1000,
    )
    BlueprintMaterial.objects.all().delete()
    Blueprint.objects.all().delete()
    Blueprint.objects.bulk_create(
        (Blueprint(id=bp, product_id=prod, product_quantity=qty) for bp, (prod, qty) in bp_products.items()),
        batch_size=1000,
    )
    BlueprintMaterial.objects.bulk_create(
        (
            BlueprintMaterial(blueprint_id=bp, material_id=mat, quantity=qty)
            for bp, mats in bp_materials.items()
            if bp in bp_products
            for mat, qty in mats.items()
        ),
        batch_size=2000,
    )
    summary = {
        "ores": len(ore_ids),
        "materials": len(material_ids),
        "yields": TypeMaterial.objects.count(),
        "blueprints": len(bp_products),
    }
    say(f"Loaded {summary['ores']} ores, {summary['materials']} materials, {summary['yields']} yield rows")
    return summary
