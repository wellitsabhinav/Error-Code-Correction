"""Build or verify the PPAS characterization from committed evidence only."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import hashlib
import io
from itertools import product
import json
import math
from pathlib import Path

from research.phase2_plus.lifecycle import SECONDS_PER_YEAR, Wafer, act_cpa_kg, embodied_kg, pareto_front, um2_to_mm2
from research.ppas.feasibility import (
    CarbonCase, budget_intervals, direct_carbon, limits, utilization_crossovers, validate_limits,
)
from research.ppas.intake import REPO, Sources, observations, require


PACKAGE = Path(__file__).resolve().parent
OUTPUTS = ("PPAS_RESULTS.csv", "CARBON_FEASIBILITY_MATRIX.csv", "CARBON_BUDGET_BOUNDARIES.csv", "ROBUST_FEASIBILITY.csv")
CONCURRENT_WITHOUT_IDLE = {"date", "phase2_plus"}
POPULATION_SIZE = {"date": 2, "phase2_plus": 2, "iscas_sram22": 2, "phase3_retiming": 2,
                   "phase3_exclusive": 3, "phase3_sram22": 1}


def ppa_gate(row, rules):
    if not row["route_complete"] or row["route_markers"] != 0:
        return "ROUTE_GATE"
    for mode in ("setup", "hold"):
        wns, tns = row.get(f"{mode}_wns_ns"), row.get(f"{mode}_tns_ns")
        if (wns is None or not math.isfinite(wns) or wns < 0 or row[f"{mode}_violations"] != 0
                or (tns is not None and (not math.isfinite(tns) or tns < 0))):
            return f"{mode.upper()}_GATE"
    default_latency = rules["other_max_latency_cycles"]
    latency = rules["date_and_phase2_max_latency_cycles"] if row["family"] in CONCURRENT_WITHOUT_IDLE else default_latency
    if (row["clock_period_ns"] != rules["clock_period_ns"] or not 0 < row["latency_cycles"] <= latency
            or not 0 < row["initiation_interval"] <= rules["max_initiation_interval_cycles"]):
        return "SERVICE_GATE"
    if row["family"] in CONCURRENT_WITHOUT_IDLE and row["stdcell_area_um2"] > rules["date_max_stdcell_area_um2"]:
        return "AREA_GATE"
    return "PASS"


def matched(rows):
    for key in ("cohort", "logical_workload", "functional_unit", "power_boundary", "service_contract", "technology",
                "seed", "pvt", "clock_period_ns", "initiation_interval", "power_method", "completed_useful_operations",
                "window_s", "macro_area_um2", "storage_words"):
        require(len({row.get(key) for row in rows}) == 1, f"Unmatched cohort {rows[0]['cohort']} on {key}")
    require(len({row["physical_identity"] for row in rows}) == len(rows), "Duplicate physical identity in a cohort")
    if rows[0]["family"] != "date":
        require(len({row["flow_identity"] for row in rows}) == 1, "Unexpected tool or flow boundary difference")
    if rows[0]["family"] != "iscas_sram22":
        require(len({row["code_identity"] for row in rows}) == 1, "Unexpected stored-code difference")
    if rows[0]["family"] not in CONCURRENT_WITHOUT_IDLE:
        require(len({row["latency_cycles"] for row in rows}) == 1, "Unexpected latency difference")
        require(len({row["idle_window_s"] for row in rows}) == 1, "Unexpected idle window difference")


def scenario_catalog(source, spec):
    assumptions = source.json(spec["scenario_source"])
    registry = {row["id"]: row for row in source.csv(spec["source_registry"])}
    nominal = (spec["nominal_wafer"], spec["nominal_grid"])
    for wafer_id, grid_id in product(assumptions["wafer_ids"], assumptions["grid_ids"]):
        profile = "nominal" if (wafer_id, grid_id) == nominal else f"{wafer_id}/{grid_id}"
        yield profile, True, wafer_id, grid_id, assumptions, registry
    sensitivity = {row["id"]: row for row in assumptions["sensitivity"]["joint_manufacturing_points"]}
    for name in spec["geometry_sensitivities"]:
        overrides = sensitivity[name]
        geometry = assumptions | overrides | {"wafer_model": assumptions["wafer_model"] | overrides}
        yield name, False, *nominal, geometry, registry


def case_record(row, scenario, model, lifetime, use):
    profile, included, wafer_id, grid_id, geometry, registry = scenario
    proxy, grid_row = registry[wafer_id], registry[grid_id]
    require(proxy["classification"] == grid_row["classification"] == "OBSERVED"
            and proxy["converted_unit"] == "kgCO2e/wafer" and grid_row["converted_unit"] == "kgCO2e/kWh",
            "Carbon source class or units differ")
    controls = geometry["wafer_model"]
    wafer = Wafer(float(proxy["converted_value"]), float(proxy["wafer_diameter_mm"]),
                  **{key: controls[key] for key in ("edge_mm", "scribe_mm", "die_yield", "aspect_ratio")})
    parent = geometry["parent_die_mm2"]
    utilization = geometry["effective_area_utilization"]
    block = um2_to_mm2(row["stdcell_area_um2"]) / utilization
    embodied = embodied_kg(wafer, model, parent, block)
    case = CarbonCase(embodied, row["active_energy_j_per_useful_operation"], row["useful_throughput_per_s"],
                      row.get("clocked_idle_w"), lifetime, use, float(grid_row["converted_value"]))
    operational = case.operational()
    total = case.total()
    found = direct_carbon(case, use, lifetime, case.grid_kg_per_kwh)
    require(found is not None and math.isclose(total, found, rel_tol=1e-12), "Lifecycle ledger disagreement")
    rate = case.active_rate
    count = rate * use * lifetime * SECONDS_PER_YEAR
    act_area = {"fixed": parent, "allocated": block, "marginal": parent + block}[model]
    cpa = wafer.kg_per_wafer / (math.pi * (wafer.diameter_mm / 2 - wafer.edge_mm) ** 2) * 100
    fixed = embodied_kg(wafer, "fixed", parent, block)
    return case, {
        "cohort": row["cohort"], "physical_identity": row["physical_identity"],
        "architecture": row["architecture"], "model": model, "scenario": profile, "in_robust_envelope": included,
        "scenario_class": "CONDITIONAL_WAFER_AND_GRID_PROXY" if included else "HYPOTHETICAL_GEOMETRY_SENSITIVITY",
        "carbon_evidence": "CONDITIONAL_MODEL", "functional_unit": row["functional_unit"],
        "power_boundary": row["power_boundary"], "wafer_source_id": wafer_id, "grid_source_id": grid_id,
        "wafer_proxy_kg_per_wafer": wafer.kg_per_wafer, "grid_kg_per_kwh": case.grid_kg_per_kwh,
        "parent_die_mm2": parent, "allocation_utilization": utilization, "effective_ecc_area_mm2": block,
        "die_yield": wafer.die_yield, "edge_exclusion_mm": wafer.edge_mm, "scribe_mm": wafer.scribe_mm,
        "die_aspect_ratio": wafer.aspect_ratio, "deployment_years": lifetime, "active_batch_utilization": use,
        "active_rate_per_s": rate, "active_energy_j_per_useful_operation": case.active_energy_j,
        "clocked_idle_w": case.idle_w, "deployment_useful_operations": count,
        "fixed_parent_manufacturing_kg": fixed, "embodied_kg": embodied,
        "marginal_increment_kg": embodied - fixed if model == "marginal" else None,
        "operational_kg": operational, "lifecycle_kg": total,
        "carbon_kg_per_billion_useful_operations": total * 1e9 / count if count else None,
        "act_style_lifecycle_kg": operational + act_cpa_kg(act_area, cpa, wafer.die_yield),
    }


def minima(values, available=None):
    among = list(values if available is None else available)
    if not among:
        return []
    best = min(values[name] for name in among)
    return sorted(name for name in among if values[name] == best)


def dominant(names, cases, use):
    """Ranking is invariant when one candidate dominates the relevant operands."""
    for candidate in sorted(names):
        if all(
            a.embodied_kg <= b.embodied_kg and a.active_energy_j * a.active_rate <= b.active_energy_j * b.active_rate
            and (use == 1.0 or a.idle_w <= b.idle_w)
            for peer in names for a, b in zip(cases[candidate], cases[peer])
        ):
            yield candidate


def verify_budget_intervals(intervals, cases, nominal_cases, nominal, worst):
    samples = 0
    expected_events = sorted({0, *nominal.values(), *worst.values()})
    require([row["budget_lower_kg"] for row in intervals] == expected_events, "Budget events incomplete")

    def numerical(case):
        return direct_carbon(case, case.utilization, case.years, case.grid_kg_per_kwh)

    independent = {"nominal_feasible": {name: numerical(case) for name, case in nominal_cases.items()},
                   "robust_feasible": {name: max(map(numerical, scenarios)) for name, scenarios in cases.items()}}
    for row, upper in zip(intervals, [*expected_events[1:], None]):
        lower = row["budget_lower_kg"]
        require(row["budget_upper_kg"] == upper, "Gap or overlap in budget partition")
        require(set(row["robust_feasible"]) <= set(row["nominal_feasible"]), "Robust set exceeds nominal set")
        budget = (lower + upper) / 2 if upper is not None else lower + max(1.0, lower)
        # Adjacent representable floats can have no interior sample.
        if budget in (lower, upper):
            continue
        for key, costs in independent.items():
            direct = sorted(name for name, cost in costs.items() if cost <= budget)
            require(direct == row[key], f"Independent budget roster differs on {key}")
            samples += 1
    return samples


def robust_summary(records):
    want = {"embodied_kg": "manufacturing", "operational_kg": "operational", "lifecycle_kg": "lifecycle"}
    extrema = {}
    for key, label in want.items():
        low, high = min(row[key] for row in records), max(row[key] for row in records)
        extrema.update({f"{label}_min_kg": low, f"{label}_max_kg": high, f"{label}_range_kg": high - low})
    return extrema


def mark_crossover_winners(crossings, cases):
    interior = sorted({row["utilization_equal_cost"] for row in crossings if row["crossover_status"] == "INTERIOR_REVERSAL"})
    cuts = [0.0, *interior, 1.0]
    winners = [minima({name: case.total(utilization=(a + b) / 2) for name, case in cases.items()})
               for a, b in zip(cuts, cuts[1:])] if interior else []
    transitions = {duty: (winners[i], winners[i + 1]) for i, duty in enumerate(interior)}
    for crossing in crossings:
        point = crossing.get("utilization_equal_cost")
        if point in transitions:
            below, above = transitions[point]
            crossing.update(lifecycle_minima_below=below, lifecycle_minima_above=above,
                            changes_lifecycle_choice=below != above)
    return sum(below != above for below, above in transitions.values())


def evaluate(rows, scenarios, spec, tables, stats):
    matched(rows)
    family, cohort = rows[0]["family"], rows[0]["cohort"]
    names = {row["physical_identity"]: row for row in rows}
    multiple = len(rows) > 1
    use = spec["active_fraction_without_clocked_idle"] if family in CONCURRENT_WITHOUT_IDLE else spec["active_fraction_with_clocked_idle"]
    require(use == 1 or all(row.get("clocked_idle_w") is not None for row in rows), "Missing measured idle")
    energy = {name: row["active_energy_j_per_useful_operation"] for name, row in names.items()}
    area = {name: row["stdcell_area_um2"] for name, row in names.items()}
    objectives = {
        name: (energy[name], area[name], row["latency_cycles"], -row["useful_throughput_per_s"])
        + ((row["clocked_idle_w"],) if use != 1 else ()) for name, row in names.items()
    }
    common = {"cohort": cohort, "family": family, "functional_unit": rows[0]["functional_unit"],
              "matched_comparison": multiple, "candidate_count": len(rows), "ppa_feasible": sorted(names),
              "ppa_pareto": list(pareto_front(objectives)), "minimum_active_energy": minima(energy), "minimum_stdcell_area": minima(area)}
    for model in spec["models"]:
        all_records = {name: [case_record(row, scenario, model, spec["lifetime_years"], use) for scenario in scenarios]
                       for name, row in names.items()}
        records = {name: [record for _, record in entries if record["in_robust_envelope"]] for name, entries in all_records.items()}
        cases = {name: [case for case, record in entries if record["in_robust_envelope"]] for name, entries in all_records.items()}
        leg = {name: next((case, record) for case, record in entries if record["scenario"] == "nominal")
               for name, entries in all_records.items()}
        nominal_case = {name: values[0] for name, values in leg.items()}
        nominal = {name: values[1]["lifecycle_kg"] for name, values in leg.items()}
        worst = {name: max(row["lifecycle_kg"] for row in entries) for name, entries in records.items()}
        act = {name: values[1]["act_style_lifecycle_kg"] for name, values in leg.items()}
        reference, robust_entry = min(nominal.values()), min(worst.values())
        dominance = list(dominant(names, cases, use))
        policies = common | {"model": model, "nominal_minimum_lifecycle": minima(nominal),
                             "robust_minimum_worst_lifecycle": minima(worst), "act_style_selection": minima(act),
                             "operand_dominance": dominance}
        intervals = list(budget_intervals(nominal, worst))
        stats["numeric_budget_roster_checks"] += verify_budget_intervals(intervals, cases, nominal_case, nominal, worst)
        for interval in intervals:
            tables[2].append(policies | {"record_type": "BUDGET_INTERVAL"} | interval | {
                "nominal_energy_choice_at_budget": minima(energy, interval["nominal_feasible"]),
                "robust_energy_choice_at_budget": minima(energy, interval["robust_feasible"]),
            })
        crossings = list(utilization_crossovers(nominal_case))
        changes = mark_crossover_winners(crossings, nominal_case)
        stats["utilization_choice_changes"] += changes
        stats[f"{family}_utilization_choice_changes"] += changes
        for crossing in crossings:
            root = crossing.get("utilization_equal_cost")
            if root is not None:
                a, b = (nominal_case[crossing[key]] for key in ("pair_left", "pair_right"))
                tie = direct_carbon(a, root, a.years, a.grid_kg_per_kwh)
                other = direct_carbon(b, root, b.years, b.grid_kg_per_kwh)
                require(math.isclose(tie, other, rel_tol=1e-10, abs_tol=1e-13), "Numerical crossover check failed")
                crossing["budget_at_equal_cost_kg"] = tie
                stats["numeric_crossover_checks"] += 1
                if crossing["crossover_status"] == "INTERIOR_REVERSAL":
                    stats["utilization_reversals"] += 1
                    stats[f"{family}_reversals"] += 1
            tables[2].append(policies | {"record_type": "UTILIZATION_CROSSOVER"} | crossing)
        if multiple:
            stats["matched_cohort_models"] += 1
            stats["operand_dominance_models"] += bool(dominance)
            stats["nominal_differs_from_minimum_energy"] += minima(nominal) != minima(energy)
            stats["nominal_differs_from_minimum_area"] += minima(nominal) != minima(area)
            stats["nominal_differs_from_act_style"] += minima(nominal) != minima(act)
            stats["robust_changes_minimum_lifecycle_selection"] += minima(nominal) != minima(worst)
            stats["nominal_only_entry_gaps"] += robust_entry > reference
        for name, entries in all_records.items():
            envelope = robust_summary(records[name])
            for case, record in entries:
                cap = limits([case], reference)
                stats["numeric_limit_checks"] += validate_limits([case], reference, cap)
                tables[1].append(record | {"reference_budget_kg": reference,
                                           "carbon_margin_kg": reference - record["lifecycle_kg"], **cap})
            for anchor, budget in (("FIRST_NOMINAL_ENTRY", reference), ("FIRST_ROBUST_ENTRY", robust_entry)):
                cap = limits(cases[name], budget)
                stats["numeric_limit_checks"] += validate_limits(cases[name], budget, cap)
                margin = min(budget - row["lifecycle_kg"] for row in records[name])
                require(margin == budget - worst[name], "Worst-case margin disagrees with scenario enumeration")
                tables[3].append({"cohort": cohort, "model": model, "physical_identity": name,
                                  "architecture": names[name]["architecture"], "functional_unit": rows[0]["functional_unit"],
                                  "budget_anchor": anchor, "reference_budget_kg": budget,
                                  "nominal_required_budget_kg": nominal[name], "robust_required_budget_kg": worst[name],
                                  "nominal_margin_kg": budget - nominal[name], "worst_case_margin_kg": margin,
                                  "scenario_count": len(cases[name]), "robust_feasible_at_budget": margin >= 0,
                                  "worst_case_scenarios": [row["scenario"] for row in records[name]
                                                           if row["lifecycle_kg"] == worst[name]], **envelope, **cap})
            if model == "allocated":
                r = leg[name][1]
                names[name].update(carbon_evidence="CONDITIONAL_MODEL", carbon_model=model,
                                   deployment_years=r["deployment_years"], active_batch_utilization=use,
                                   embodied_kg=r["embodied_kg"], operational_kg=r["operational_kg"], lifecycle_kg=r["lifecycle_kg"],
                                   carbon_kg_per_billion_useful_operations=r["carbon_kg_per_billion_useful_operations"],
                                   reference_budget_kg=reference, carbon_margin_kg=reference - nominal[name],
                                   worst_case_carbon_margin_kg=reference - worst[name], **envelope)


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    fields = list(dict.fromkeys(key for row in rows for key in row))
    writer = csv.DictWriter(stream, fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows({key: json.dumps(value, separators=(",", ":")) if isinstance(value, list) else value
                      for key, value in row.items()} for row in rows)
    return stream.getvalue().encode("utf-8")


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def build():
    contract_file = PACKAGE / "contract.json"
    contract = json.loads(contract_file.read_text(encoding="utf-8"))
    duration = datetime.fromisoformat(contract["deadline_utc"]) - datetime.fromisoformat(contract["started_utc"])
    require(duration.total_seconds() == 3 * 3600, "Unexpected initial budget")
    source = Sources(contract["parent_commit"])
    for name in ("research/phase2_plus/lifecycle.py", "research/phase2_plus/evidence.py"):
        require((REPO / name).read_bytes() == source.blob(name), f"Reused implementation differs from the pinned parent: {name}")
    rows = sorted(observations(source, contract), key=lambda row: (row["cohort"], row["architecture"]))
    tables = (rows, [], [], [])
    stats = Counter()
    eligible = defaultdict(list)
    spec = contract["deployment"]
    scenarios = list(scenario_catalog(source, spec))
    require(sum(scenario[1] for scenario in scenarios) == 9, "Robust scenario population differs")
    for row in rows:
        gate = ppa_gate(row, contract["evidence"])
        row.update(ppa_gate=gate, ppa_feasible=gate == "PASS", paired_admissible=False,
                   clock_frequency_mhz=1000 / row["clock_period_ns"],
                   scheduled_throughput_per_s=1e9 / (row["clock_period_ns"] * row["initiation_interval"]))
        eligible_carbon = gate == "PASS" and not row.get("excluded_reason") and row.get("window_s") is not None
        row["carbon_input_admission"] = "ADMITTED" if eligible_carbon else "UNAVAILABLE"
        if eligible_carbon:
            eligible[row["cohort"]].append(row)
    for cohort, population in sorted(eligible.items()):
        require(len(population) == POPULATION_SIZE[population[0]["family"]], f"Incomplete qualified population for {cohort}")
        matched_pair = len(population) > 1
        stats["matched_cohorts" if matched_pair else "single_architecture_cohorts"] += 1
        for row in population:
            row["paired_admissible"] = matched_pair
        evaluate(population, scenarios, spec, tables, stats)
    require(stats["matched_cohorts"] > 0 and stats["numeric_limit_checks"] > 0, "Study lacks matched numerical evidence")

    phase3_decision = "campaigns/phase3_joint_optimization_r1/results/research_decision.json"
    phase4_decision = "research/phase4_n1/RESULTS.md"
    reuse_decision = "campaigns/memory_state_reuse_r1/manifest.json"
    retiming = source.json(phase3_decision)
    require(retiming["publication_decision"] == "NO_GO_FOR_JOINT_NOVELTY"
            and retiming["retimed_heldout_energy_and_area_pass"] and source.json(reuse_decision)["decision"] == "NO_GO"
            and b"NO-GO before candidate RTL and routing" in source.blob(phase4_decision), "Prior research decision differs")
    decision = {"parent_commit": source.commit, "study_id": contract["study_id"], "methodology": "GO",
                "engineering": "GO_CONDITIONAL" if stats["iscas_sram22_utilization_choice_changes"] > 0 else "NOT_ESTABLISHED",
                "engineering_scope": "Matched deployment assumptions and ECC-logic energy; no calibrated whole-SRAM conclusion",
                "publication": "NO_GO", "publication_reason": "Application of established lifecycle, budget and robust feasibility methods",
                "permanent_characterization_methodology": True, "physical_jobs_started": 0,
                "prior_decisions": {"joint_optimization": ["NO_GO", phase3_decision],
                                    "codeword_isolation": ["NO_GO", phase4_decision],
                                    "memory_state_reuse": ["NO_GO", reuse_decision],
                                    "phase3_retiming": ["GO_REGISTERED_RAW_ECHO_INTERFACE_ONLY", phase3_decision]},
                "matrix_rows_by_family": dict(Counter(row["family"] for row in rows)),
                "unavailable_carbon_rows": sum(row["carbon_input_admission"] == "UNAVAILABLE" for row in rows),
                "statistics": dict(stats)}
    outputs = {name: csv_bytes(table) for name, table in zip(OUTPUTS, tables)}
    outputs["RESEARCH_DECISION.json"] = json_bytes(decision)
    outputs["evidence_manifest.json"] = json_bytes({"parent_commit": source.commit,
                                                  "contract_sha256": hashlib.sha256(contract_file.read_bytes()).hexdigest(),
                                                  "input_representation": "Git filtered bytes at pinned parent",
                                                  "input_sha256": source.hashes,
                                                  "derivation_sha256": {name: hashlib.sha256((PACKAGE / name).read_bytes()).hexdigest()
                                                                        for name in ("build.py", "intake.py", "feasibility.py")},
                                                  "output_sha256": {key: hashlib.sha256(value).hexdigest() for key, value in outputs.items()}})
    return outputs, decision


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="Refresh only derived PPAS files")
    mode.add_argument("--check", action="store_true", help="Verify derived PPAS files without writing (default)")
    args = parser.parse_args()
    outputs, decision = build()
    for name, value in outputs.items():
        path = PACKAGE / name
        if args.write:
            path.write_bytes(value)
        else:
            require(path.is_file() and path.read_bytes() == value, f"PPAS output differs: {name}")
    print(json.dumps(decision, sort_keys=True))


if __name__ == "__main__":
    main()
