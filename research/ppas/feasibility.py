"""Evaluate carbon caps and exact budget intervals for a finite evidence population."""

from dataclasses import dataclass
from itertools import combinations
import math

from research.phase2_plus.lifecycle import JOULES_PER_KWH, SECONDS_PER_YEAR, deployment, nonnegative


@dataclass(frozen=True)
class CarbonCase:
    embodied_kg: float
    active_energy_j: float
    active_rate: float
    idle_w: float | None
    years: float
    utilization: float
    grid_kg_per_kwh: float

    def __post_init__(self):
        for field, value in vars(self).items():
            if value is not None:
                nonnegative(value, field)
        if self.utilization > 1:
            raise ValueError("Utilization exceeds one")

    def operational(self, *, utilization=None, years=None, grid=None):
        u = self.utilization if utilization is None else utilization
        life = self.years if years is None else years
        intensity = self.grid_kg_per_kwh if grid is None else grid
        if nonnegative(u, "utilization") > 1:
            raise ValueError("Utilization exceeds one")
        seconds = nonnegative(life, "years") * SECONDS_PER_YEAR
        nonnegative(intensity, "grid intensity")
        if seconds == 0 or intensity == 0:
            return 0.0
        # Use the parent lifecycle implementation with disjoint active/idle time.
        interval = deployment(seconds, u, self.active_rate, intensity, {"useful": 1.0})
        return interval.carbon_kg({"useful": self.active_energy_j}, self.idle_w)

    def total(self, **settings):
        operational = self.operational(**settings)
        return None if operational is None else self.embodied_kg + operational


@dataclass(frozen=True)
class Limit:
    status: str
    value: float | None = None


@dataclass(frozen=True)
class DutyRange:
    status: str
    lower: float | None = None
    upper: float | None = None


def utilization_range(cases, budget):
    """Intersect closed affine sublevel sets, including falling slopes."""
    nonnegative(budget, "carbon budget")
    lower, upper, missing_idle = 0.0, 1.0, False
    for case in cases:
        if budget < case.embodied_kg:
            return DutyRange("INFEASIBLE")
        idle, active = case.total(utilization=0), case.total(utilization=1)
        if idle is None:
            missing_idle = True
            continue
        if budget < min(idle, active):
            return DutyRange("INFEASIBLE")
        if budget >= max(idle, active):
            continue
        bound = (budget - idle) / (active - idle)
        if active > idle:
            upper = min(upper, bound)
        else:
            lower = max(lower, bound)
    if lower > upper:
        return DutyRange("INFEASIBLE")
    if missing_idle:
        if upper == 1 and all(case.total(utilization=1) <= budget for case in cases):
            return DutyRange("FULL_ACTIVITY_FEASIBLE_INTERIOR_UNKNOWN", upper=1.0)
        return DutyRange("UNAVAILABLE_MISSING_IDLE")
    return DutyRange("FULL_RANGE" if (lower, upper) == (0.0, 1.0) else "BOUNDED", lower, upper)


def capped_rate(budget, cases, coefficient):
    """Solve all c + k*x <= budget over x >= 0."""
    if any(budget < case.embodied_kg for case in cases):
        return Limit("INFEASIBLE")
    slopes = [(case, coefficient(case)) for case in cases]
    if any(value is None for _, value in slopes):
        return Limit("UNAVAILABLE")
    ceilings = [(budget - case.embodied_kg) / value for case, value in slopes if value > 0]
    return Limit("FINITE", min(ceilings)) if ceilings else Limit("UNBOUNDED")


def limits(cases, budget):
    """Compute one-variable ceilings with all other scenario coordinates fixed."""
    if not cases:
        raise ValueError("Require at least one carbon scenario")
    duty = utilization_range(cases, budget)
    lifetime = capped_rate(budget, cases, lambda case: case.operational(years=1.0))
    grid = capped_rate(budget, cases, lambda case: case.operational(grid=1.0))
    operations = [case.operational() for case in cases]
    if any(value is not None and value > budget for value in operations):
        manufacturing = Limit("INFEASIBLE")
    elif any(value is None for value in operations):
        manufacturing = Limit("UNAVAILABLE")
    else:
        manufacturing = Limit("FINITE", budget - max(operations))
    return {"utilization_status": duty.status, "min_utilization": duty.lower, "max_utilization": duty.upper,
            "lifetime_status": lifetime.status, "max_lifetime_years": lifetime.value,
            "grid_status": grid.status, "max_grid_kg_per_kwh": grid.value,
            "manufacturing_status": manufacturing.status, "max_manufacturing_kg": manufacturing.value}


def budget_intervals(nominal, worst):
    """Partition B >= 0. Candidates enter at equality, so intervals are [lo, hi)."""
    if not nominal or nominal.keys() != worst.keys():
        raise ValueError("Budget rules require the same nonempty candidate population")
    if any(worst[name] < nominal[name] for name in nominal):
        raise ValueError("Worst-case cost must include the nominal scenario")
    events = sorted({0.0, *nominal.values(), *worst.values()})
    if events[0] < 0 or not all(math.isfinite(value) for value in events):
        raise ValueError("Budget entry events require finite nonnegative carbon")
    for lower, upper in zip(events, [*events[1:], None]):
        yield {"budget_lower_kg": lower, "budget_upper_kg": upper,
               "nominal_feasible": sorted(name for name, cost in nominal.items() if cost <= lower),
               "robust_feasible": sorted(name for name, cost in worst.items() if cost <= lower),
               "nominal_entrants": sorted(name for name, cost in nominal.items() if cost == lower),
               "robust_entrants": sorted(name for name, cost in worst.items() if cost == lower)}


def utilization_crossovers(cases):
    """Find each nominal pair's equal-cost point as duty changes at fixed life and grid."""
    for left, right in combinations(sorted(cases), 2):
        a, b = cases[left], cases[right]
        endpoints = [case.total(utilization=u) for u in (0, 1) for case in (a, b)]
        record = {"pair_left": left, "pair_right": right}
        if None in endpoints:
            yield record | {"crossover_status": "UNAVAILABLE_MISSING_IDLE"}
            continue
        idle_delta, active_delta = endpoints[0] - endpoints[1], endpoints[2] - endpoints[3]
        record.update(left_minus_right_at_idle_kg=idle_delta, left_minus_right_at_full_active_kg=active_delta)
        if idle_delta == active_delta:
            yield record | {"crossover_status": "TIE_ALL_DUTIES" if not idle_delta else "CONSTANT_ORDER"}
            continue
        root = -idle_delta / (active_delta - idle_delta)
        status = "INTERIOR_REVERSAL" if 0 < root < 1 else "ENDPOINT_TIE" if root in (0, 1) else "OUTSIDE_DOMAIN"
        yield record | {"crossover_status": status, "utilization_equal_cost": root if 0 <= root <= 1 else None}


def direct_carbon(case, u, years, grid, embodied=None):
    """Independent energy ledger for checking the analytical inverses."""
    manufacturing = case.embodied_kg if embodied is None else embodied
    if years == 0 or grid == 0:
        return manufacturing
    if u < 1 and case.idle_w is None:
        return None
    duration = years * SECONDS_PER_YEAR
    useful_operations = duration * u * case.active_rate
    active_j = case.active_energy_j * useful_operations
    idle_j = 0.0 if u == 1 else duration * (1 - u) * case.idle_w
    return manufacturing + (active_j + idle_j) / JOULES_PER_KWH * grid


def validate_limits(cases, budget, result):
    """Check sampled sublevel sets and finite boundary tightness using the energy ledger."""
    samples = 0
    status = result["utilization_status"]
    for index in range(33):
        u = index / 32
        values = [direct_carbon(case, u, case.years, case.grid_kg_per_kwh) for case in cases]
        if None in values or math.isclose(max(values), budget, rel_tol=1e-10, abs_tol=1e-13):
            continue
        if status in ("FULL_RANGE", "BOUNDED", "INFEASIBLE"):
            expected = status != "INFEASIBLE" and result["min_utilization"] <= u <= result["max_utilization"]
            if expected != (max(values) <= budget):
                raise ValueError("Numerical duty feasibility differs from the analytical interval")
            samples += 1

    for name in ("min_utilization", "max_utilization", "max_lifetime_years", "max_grid_kg_per_kwh", "max_manufacturing_kg"):
        value = result[name]
        if value is None or (name in ("min_utilization", "max_utilization") and value in (0, 1)):
            continue
        calculated = [direct_carbon(case,
                                    value if name.endswith("utilization") else case.utilization,
                                    value if name == "max_lifetime_years" else case.years,
                                    value if name == "max_grid_kg_per_kwh" else case.grid_kg_per_kwh,
                                    value if name == "max_manufacturing_kg" else None)
                      for case in cases]
        if not math.isclose(max(calculated), budget, rel_tol=1e-10, abs_tol=1e-13):
            raise ValueError(f"Numerical boundary check failed for {name}")
        samples += 1
    return samples
