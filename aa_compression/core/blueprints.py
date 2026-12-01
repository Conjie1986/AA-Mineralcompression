"""Blueprint maths: how many materials a manufacturing job really needs.

EVE's formula for each material in a job:
    required = max(runs, ceil(round(runs * base_quantity * modifier, 2)))
    modifier = (1 - ME/100) * (1 - structure role bonus) * (1 - rig bonus)
    rig bonus = rig base bonus * security multiplier
"""

import math
from dataclasses import dataclass

STRUCTURES = {
    "station": ("NPC station / other", 0.0),
    "ec": ("Engineering Complex (Raitaru / Azbel / Sotiyo) - 1% role bonus", 1.0),
}
RIGS = {
    "none": ("No material rig", 0.0),
    "t1": ("T1 material efficiency rig (2%)", 2.0),
    "t2": ("T2 material efficiency rig (2.4%)", 2.4),
}
SECURITY = {
    "high": ("High-sec (rig x1.0)", 1.0),
    "low": ("Low-sec (rig x1.9)", 1.9),
    "null": ("Null-sec / wormhole (rig x2.1)", 2.1),
}


@dataclass
class JobSettings:
    me: int = 10
    structure: str = "ec"
    rig: str = "none"
    security: str = "null"

    @property
    def rig_percent(self):
        return RIGS.get(self.rig, RIGS["none"])[1] * SECURITY.get(self.security, SECURITY["high"])[1]

    @property
    def modifier(self):
        me = max(0, min(int(self.me), 10))
        role = STRUCTURES.get(self.structure, STRUCTURES["station"])[1]
        return (1 - me / 100) * (1 - role / 100) * (1 - self.rig_percent / 100)

    @property
    def saving_percent(self):
        return round((1 - self.modifier) * 100, 3)


def job_materials(base_materials, runs, settings):
    """{material_id: base qty per run} -> {material_id: qty for this job}."""
    mod = settings.modifier
    return {
        m: max(runs, math.ceil(round(runs * q * mod, 2)))
        for m, q in base_materials.items()
    }


def expand(product_id, runs, top, component=None, build_components=False, catalogue=None):
    """
    Work out everything needed to build `runs` runs of the blueprint for product_id.

    catalogue: {product_id: (product_quantity, {material_id: base qty})}
    top / component: JobSettings for the main job and for component jobs.
    build_components: if True, any material that has its own blueprint is built
                      (one level deep, e.g. capital components for a dreadnought).

    Returns (raw_needs {material_id: qty}, jobs list of dicts).
    """
    catalogue = catalogue or {}
    component = component or top
    _qty, base = catalogue[product_id]
    first = job_materials(base, runs, top)
    jobs = [{"product_id": product_id, "runs": runs, "makes": runs * _qty, "materials": first, "settings": top}]

    needs = {}
    for mat, qty in first.items():
        if build_components and mat in catalogue:
            per_run, sub_base = catalogue[mat]
            sub_runs = math.ceil(qty / per_run)
            sub = job_materials(sub_base, sub_runs, component)
            jobs.append(
                {"product_id": mat, "runs": sub_runs, "makes": sub_runs * per_run, "needed": qty,
                 "materials": sub, "settings": component}
            )
            for m, q in sub.items():
                needs[m] = needs.get(m, 0) + q
        else:
            needs[mat] = needs.get(mat, 0) + qty
    return needs, jobs
