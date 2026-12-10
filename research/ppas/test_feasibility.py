"""Independent checks for degenerate and mixed-slope carbon constraints."""

import pytest

from research.phase2_plus.lifecycle import JOULES_PER_KWH, SECONDS_PER_YEAR
from research.ppas.feasibility import CarbonCase, budget_intervals, limits, utilization_crossovers, validate_limits


def trial(active, idle, *, embodied=0, grid=JOULES_PER_KWH / SECONDS_PER_YEAR):
    # One year at the reference grid makes one watt yield one kg CO2e.
    return CarbonCase(embodied, active, 1, idle, 1, 0.25, grid)


def test_mixed_slopes_have_interior_feasible_band():
    cases = [trial(4, 0), trial(0, 4)]
    allowed = limits(cases, 3)
    assert allowed["utilization_status"] == "BOUNDED"
    assert (allowed["min_utilization"], allowed["max_utilization"]) == pytest.approx((0.25, 0.75))
    assert allowed["max_lifetime_years"] == pytest.approx(1)
    assert allowed["max_manufacturing_kg"] == pytest.approx(0)
    assert validate_limits(cases, 3, allowed) > 32
    assert limits(cases, 1)["utilization_status"] == "INFEASIBLE"


def test_constant_and_zero_denominators():
    flat = [trial(2, 2, embodied=1)]
    assert limits(flat, 3)["utilization_status"] == "FULL_RANGE"
    assert limits(flat, 2)["utilization_status"] == "INFEASIBLE"
    no_operational = limits([trial(0, 0, embodied=2)], 2)
    assert no_operational["utilization_status"] == "FULL_RANGE"
    assert no_operational["lifetime_status"] == no_operational["grid_status"] == "UNBOUNDED"
    assert no_operational["max_lifetime_years"] is None
    assert limits([trial(0, 0, embodied=2)], 1)["lifetime_status"] == "INFEASIBLE"


def test_missing_idle_is_never_assumed_zero():
    case = trial(3, None)
    assert limits([case], 3)["utilization_status"] == "FULL_ACTIVITY_FEASIBLE_INTERIOR_UNKNOWN"
    incomplete = limits([case], 2)
    assert incomplete["utilization_status"] == "UNAVAILABLE_MISSING_IDLE"
    assert incomplete["grid_status"] == "UNAVAILABLE"
    assert incomplete["manufacturing_status"] == "UNAVAILABLE"
    assert incomplete["max_utilization"] is None
    carbon_free = limits([trial(3, None, embodied=1, grid=0)], 1)
    assert carbon_free["utilization_status"] == "FULL_RANGE"
    assert carbon_free["lifetime_status"] == "UNBOUNDED"


def test_exact_budget_partition_includes_ties_and_zero():
    rows = list(budget_intervals({"a": 0, "b": 2, "c": 2}, {"a": 3, "b": 3, "c": 4}))
    assert [(row["budget_lower_kg"], row["budget_upper_kg"]) for row in rows] == [(0, 2), (2, 3), (3, 4), (4, None)]
    assert rows[0]["nominal_entrants"] == ["a"]
    assert rows[1]["nominal_entrants"] == ["b", "c"]
    assert rows[2]["robust_feasible"] == ["a", "b"]
    assert rows[3]["robust_feasible"] == ["a", "b", "c"]
    with pytest.raises(ValueError):
        list(budget_intervals({"a": 1}, {"b": 2}))


@pytest.mark.parametrize(("a", "b", "status", "root"), [
    (trial(4, 0), trial(0, 4), "INTERIOR_REVERSAL", 0.5),
    (trial(4, 0), trial(4, 4), "ENDPOINT_TIE", 1),
    (trial(4, 4), trial(4, 4), "TIE_ALL_DUTIES", None),
    (trial(4, 4), trial(3, 0), "OUTSIDE_DOMAIN", None),
    (trial(4, None), trial(3, 0), "UNAVAILABLE_MISSING_IDLE", None),
])
def test_crossover_status(a, b, status, root):
    row = next(utilization_crossovers({"a": a, "b": b}))
    assert row["crossover_status"] == status
    if root is None:
        assert row.get("utilization_equal_cost") is None
    else:
        assert row["utilization_equal_cost"] == pytest.approx(root)
