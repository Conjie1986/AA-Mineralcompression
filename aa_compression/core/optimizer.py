"""Pick the cheapest mix of compressed ore (and optionally raw minerals) that covers a
shopping list once refined.

This is a small integer linear program:
  minimise   sum(cost_i * x_i)
  subject to sum(yield_i,m * efficiency * x_i) >= need_m   for every needed material m
             x_i is a whole number of reprocessing batches (portions)

cost_i includes the market price and, optionally, hauling cost per m³ - which is what
makes compressed ore beat buying bulky minerals.
"""

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp


@dataclass
class Candidate:
    id: int
    name: str
    price: float  # ISK per unit
    volume: float  # m³ per unit
    portion_size: int  # units per reprocessing batch (1 for raw minerals)
    yields: dict  # material_id -> quantity per batch at 100%
    refined: bool = True  # False = buy the mineral itself, no refining loss


@dataclass
class Result:
    ok: bool
    message: str = ""
    purchases: list = field(default_factory=list)
    materials: list = field(default_factory=list)
    byproducts: list = field(default_factory=list)
    unavailable: list = field(default_factory=list)
    total_cost: float = 0.0
    total_volume: float = 0.0
    haul_cost: float = 0.0
    direct_cost: float | None = None

    def as_dict(self):
        return self.__dict__.copy()


def _produced(candidate, batches, efficiency):
    eff = efficiency if candidate.refined else 1.0
    # EVE floors the output of each reprocessed stack.
    return {m: math.floor(batches * q * eff + 1e-9) for m, q in candidate.yields.items()}


def optimize(needs, candidates, efficiency, haul_isk_per_m3=0.0, names=None, time_limit=30):
    """
    needs:       {material_id: quantity still needed}
    candidates:  list[Candidate] with a price
    efficiency:  refining yield as a fraction, e.g. 0.906
    names:       {type_id: name} for nicer output
    """
    names = names or {}
    needs = {m: int(q) for m, q in needs.items() if q > 0}
    if not needs:
        return Result(ok=True, message="Nothing left to buy - you already have everything.")

    unavailable = [m for m in needs if not any(m in c.yields for c in candidates)]
    targets = [m for m in needs if m not in unavailable]
    pool = [c for c in candidates if c.price and any(m in c.yields for m in targets)]
    if not targets or not pool:
        return Result(
            ok=False,
            message="None of these items can be made from priced compressed ore.",
            unavailable=[{"id": m, "name": names.get(m, str(m)), "quantity": needs[m]} for m in unavailable],
        )

    cost = np.array([c.portion_size * (c.price + c.volume * haul_isk_per_m3) for c in pool])
    matrix = np.array(
        [[c.yields.get(m, 0) * (efficiency if c.refined else 1.0) for c in pool] for m in targets]
    )

    goal = {m: needs[m] for m in targets}
    x = None
    for _ in range(6):  # re-solve if rounding down each stack left us a few units short
        lb = np.array([goal[m] for m in targets], dtype=float)
        res = milp(
            c=cost,
            constraints=LinearConstraint(matrix, lb=lb, ub=np.inf),
            integrality=np.ones(len(pool)),
            bounds=Bounds(0, np.inf),
            options={"time_limit": time_limit},
        )
        if res.x is None:
            return Result(ok=False, message=f"Optimiser failed: {res.message}")
        x = [int(round(v)) for v in res.x]
        produced = {}
        for c, batches in zip(pool, x):
            for m, q in _produced(c, batches, efficiency).items():
                produced[m] = produced.get(m, 0) + q
        short = {m: needs[m] - produced.get(m, 0) for m in targets if produced.get(m, 0) < needs[m]}
        if not short:
            break
        for m, gap in short.items():
            goal[m] += gap
    else:
        return Result(ok=False, message="Could not find a plan that covers everything.")

    result = Result(ok=True)
    for c, batches in zip(pool, x):
        if batches <= 0:
            continue
        units = batches * c.portion_size
        result.purchases.append(
            {
                "id": c.id,
                "name": c.name,
                "units": units,
                "batches": batches,
                "refined": c.refined,
                "unit_price": c.price,
                "cost": units * c.price,
                "volume": units * c.volume,
            }
        )
    result.purchases.sort(key=lambda p: (not p["refined"], -p["cost"]))
    result.total_cost = sum(p["cost"] for p in result.purchases)
    result.total_volume = sum(p["volume"] for p in result.purchases)
    result.haul_cost = result.total_volume * haul_isk_per_m3

    for m in targets:
        got = produced.get(m, 0)
        result.materials.append(
            {"id": m, "name": names.get(m, str(m)), "needed": needs[m], "produced": got, "surplus": got - needs[m]}
        )
    result.byproducts = sorted(
        (
            {"id": m, "name": names.get(m, str(m)), "quantity": q}
            for m, q in produced.items()
            if m not in needs and q > 0
        ),
        key=lambda r: r["name"],
    )
    result.unavailable = [{"id": m, "name": names.get(m, str(m)), "quantity": needs[m]} for m in unavailable]
    return result
