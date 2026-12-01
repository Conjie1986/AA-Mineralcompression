"""Glue between the database, the parser and the optimiser."""

import logging
import math

from ..models import Blueprint, BlueprintMaterial, EveType, TypeMaterial
from .blueprints import RIGS, SECURITY, STRUCTURES, JobSettings, expand
from .optimizer import Candidate, optimize
from .parser import parse_items
from .prices import update_prices

logger = logging.getLogger(__name__)


def multibuy(rows):
    """EVE multibuy accepts one 'Name<TAB>Quantity' per line."""
    return "\n".join(f"{name}\t{qty}" for name, qty in rows if qty > 0)


def _load_catalogue():
    types = {t.id: t for t in EveType.objects.all()}
    yields = {}
    for tm in TypeMaterial.objects.all():
        yields.setdefault(tm.eve_type_id, {})[tm.material_id] = tm.quantity
    by_name = {t.name.lower(): t for t in types.values()}
    refinable = {m for mats in yields.values() for m in mats}
    return types, yields, by_name, refinable


def blueprint_catalogue(product_ids):
    """{product_id: (units per run, {material_id: base qty})} for these products and their inputs."""
    bps = {bp.product_id: bp for bp in Blueprint.objects.filter(product_id__in=product_ids)}
    mats = {}
    for bm in BlueprintMaterial.objects.filter(blueprint__in=bps.values()):
        mats.setdefault(bm.blueprint_id, {})[bm.material_id] = bm.quantity
    return {pid: (bp.product_quantity, mats.get(bp.id, {})) for pid, bp in bps.items()}


def find_product(name):
    """Case-insensitive lookup of something that has a manufacturing blueprint."""
    name = (name or "").strip()
    if name.lower().endswith(" blueprint"):
        name = name[: -len(" blueprint")]
    bp = Blueprint.objects.select_related("product").filter(product__name__iexact=name).first()
    return bp.product if bp else None


def blueprint_needs(settings, names):
    """Expand a blueprint into raw materials. Returns (needs {id: qty}, summary dict) or raises ValueError."""
    product = find_product(settings.get("product"))
    if not product:
        raise ValueError(f"No blueprint found for '{settings.get('product')}'. Check the spelling.")
    runs = max(1, int(settings.get("runs") or 1))
    top = JobSettings(
        me=settings.get("me", 10),
        structure=settings.get("structure", "ec"),
        rig=settings.get("rig", "none"),
        security=settings.get("security", "null"),
    )
    component = JobSettings(
        me=settings.get("component_me", 10),
        structure=top.structure,
        rig=settings.get("component_rig", top.rig),
        security=top.security,
    )
    catalogue = blueprint_catalogue([product.id])
    first_mats = catalogue[product.id][1]
    build_components = bool(settings.get("build_components"))
    if build_components:
        catalogue.update(blueprint_catalogue(list(first_mats)))
    needs, jobs = expand(product.id, runs, top, component, build_components, catalogue)

    def job_row(job):
        js = job["settings"]
        return {
            "product": names.get(job["product_id"], str(job["product_id"])),
            "product_id": job["product_id"],
            "runs": job["runs"],
            "makes": job["makes"],
            "needed": job.get("needed"),
            "me": js.me,
            "saving_percent": js.saving_percent,
            "materials": sorted(
                ({"name": names.get(m, str(m)), "quantity": q} for m, q in job["materials"].items()),
                key=lambda r: r["name"],
            ),
        }

    summary = {
        "product": product.name,
        "product_id": product.id,
        "runs": runs,
        "me": top.me,
        "structure": STRUCTURES.get(top.structure, STRUCTURES["station"])[0],
        "rig": RIGS.get(top.rig, RIGS["none"])[0],
        "security": SECURITY.get(top.security, SECURITY["high"])[0],
        "saving_percent": top.saving_percent,
        "build_components": build_components,
        "component_me": component.me,
        "component_saving_percent": component.saving_percent,
        "jobs": [job_row(j) for j in jobs],
    }
    summary["component_multibuy"] = multibuy(
        (r["product"], r["makes"]) for r in summary["jobs"][1:]
    )
    summary["bill_of_materials"] = multibuy(
        sorted(((names.get(m, str(m)), q) for m, q in needs.items()), key=lambda r: r[0])
    )
    return needs, summary


def build_plan(needed_text="", have_text="", yield_percent=90.6, haul_isk_per_m3=0.0, allow_minerals=True,
               blueprint=None):
    """Return a plain dict (JSON-safe) describing what to buy.

    blueprint: optional dict with product, runs, me, structure, rig, security,
               build_components, component_me, component_rig.
    """
    warnings = []
    try:
        update_prices()
    except Exception as exc:  # network problems shouldn't break the page
        logger.warning("Price refresh failed: %s", exc)
        warnings.append("Could not refresh market prices - using the last known prices.")

    types, yields, by_name, refinable = _load_catalogue()
    if not yields:
        return {
            "ok": False,
            "message": "No ore data loaded yet. An admin needs to run: python manage.py compression_load_sde",
        }
    efficiency = max(0.0, min(float(yield_percent), 100.0)) / 100.0

    needed, bad_needed = parse_items(needed_text)
    have, bad_have = parse_items(have_text)

    bp_summary = None
    if blueprint and blueprint.get("product"):
        names = {t.id: t.name for t in types.values()}
        try:
            bp_needs, bp_summary = blueprint_needs(blueprint, names)
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}
        for m, q in bp_needs.items():
            name = names.get(m, str(m))
            key = next((k for k in needed if k.lower() == name.lower()), name)
            needed[key] = needed.get(key, 0) + q
    if not needed:
        return {"ok": False, "message": "Nothing to plan - paste some materials or choose a blueprint."}

    needs, other_items = {}, []
    for name, qty in needed.items():
        t = by_name.get(name.lower())
        if t and t.id in refinable:
            needs[t.id] = needs.get(t.id, 0) + qty
        else:
            other_items.append({"name": t.name if t else name, "quantity": qty, "known": bool(t)})

    # Subtract what's already in the hangar. Compressed ore on hand counts as refined output.
    have_rows = []
    for name, qty in have.items():
        t = by_name.get(name.lower())
        if not t:
            warnings.append(f"Ignored unknown item in 'already have': {name}")
            continue
        if t.id in yields:
            batches = qty // t.portion_size
            for m, q in yields[t.id].items():
                got = math.floor(batches * q * efficiency + 1e-9)
                if m in needs:
                    needs[m] -= got
            have_rows.append({"name": t.name, "quantity": qty, "refined": True})
        elif t.id in needs:
            needs[t.id] -= qty
            have_rows.append({"name": t.name, "quantity": qty, "refined": False})
        else:
            for row in other_items:
                if row["name"].lower() == t.name.lower():
                    row["quantity"] = max(0, row["quantity"] - qty)
            have_rows.append({"name": t.name, "quantity": qty, "refined": False})
    original_needs = {m: q for m, q in needs.items()}
    needs = {m: q for m, q in needs.items() if q > 0}

    candidates = [
        Candidate(
            id=t.id,
            name=t.name,
            price=t.price,
            volume=t.volume,
            portion_size=t.portion_size,
            yields=yields[t.id],
            refined=True,
        )
        for t in types.values()
        if t.is_compressed_ore and t.enabled and t.price and t.id in yields
    ]
    if allow_minerals:
        candidates += [
            Candidate(
                id=t.id, name=t.name, price=t.price, volume=t.volume,
                portion_size=1, yields={t.id: 1}, refined=False,
            )
            for m in needs
            if (t := types.get(m)) and t.price
        ]

    names = {t.id: t.name for t in types.values()}
    result = optimize(needs, candidates, efficiency, haul_isk_per_m3, names=names).as_dict()

    # Compare: buy every mineral outright and haul it.
    direct_cost = 0.0
    for m, q in needs.items():
        t = types.get(m)
        if not t or not t.price:
            direct_cost = None
            break
        direct_cost += q * (t.price + t.volume * haul_isk_per_m3)
    result["direct_cost"] = direct_cost
    result["grand_total"] = result.get("total_cost", 0) + result.get("haul_cost", 0)
    if direct_cost and result["ok"] and result["purchases"]:
        result["saving"] = direct_cost - result["grand_total"]

    result["multibuy"] = multibuy((p["name"], p["units"]) for p in result.get("purchases", []))
    result["ore_multibuy"] = multibuy((p["name"], p["units"]) for p in result.get("purchases", []) if p["refined"])
    result["mineral_multibuy"] = multibuy((p["name"], p["units"]) for p in result.get("purchases", []) if not p["refined"])
    result["other_items"] = [r for r in other_items if r["quantity"] > 0]
    result["other_multibuy"] = multibuy((r["name"], r["quantity"]) for r in result["other_items"])
    result["have"] = have_rows
    result["covered_by_hangar"] = sorted(
        names.get(m, str(m)) for m, q in original_needs.items() if q <= 0
    )
    result["blueprint"] = bp_summary
    result["bad_lines"] = bad_needed + bad_have
    result["warnings"] = warnings
    result["yield_percent"] = round(efficiency * 100, 2)
    priced = [t.price_updated for t in types.values() if t.price_updated]
    result["prices_as_of"] = min(priced).strftime("%Y-%m-%d %H:%M UTC") if priced else None
    return result
