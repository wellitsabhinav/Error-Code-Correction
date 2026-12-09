#!/usr/bin/env python3
"""Derive service, activity-qualified power, and conditional carbon from preserved receipts."""

import argparse
import csv
from itertools import combinations, product
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile

from measure_workload import (
    CAMPAIGN, CONTRACT, CONTROLS, EXECUTION, OPERATIONS, PARENT_CONTRACT, ROOT, corners, digest,
    extract_case, parent_cases, read_json, validate_simulation, workload_vectors, write_json,
)
from green_ecc_phy.matrices import conventional_extended_hamming, hsiao_odd_column
from reproduce import report
from research.phase2_plus.lifecycle import deployment, pareto_front


CASE_NAMES = ("extended_hamming", "hsiao")
ACTIVE = tuple(name for name, spec in OPERATIONS.items() if spec["active"])
IDLE = tuple(name for name, spec in OPERATIONS.items() if not spec["active"])
POWER = ("internal", "switching", "leakage", "total")
UNAVAILABLE = {"whole_memory_energy_j": None, "silicon_measured_fmax_hz": None,
               "field_fault_rate": None, "marginal_embodied_kgco2e": None,
               "full_lifecycle_kgco2e": None, "foundry_signoff_pass": None}


def service_proof():
    """Check the algebraic service of each systematic matrix for any linear codeword."""
    results = {}
    for name, definition in zip(CASE_NAMES, (conventional_extended_hamming(), hsiao_odd_column()), strict=True):
        h, g = definition["H"], definition["G"]
        n, k, r = len(h[0]), len(g), len(h)
        if (n, k, r) != (72, 64, 8):
            raise ValueError("Unexpected SECDED dimensions")
        if any(g[i][:k] != [int(i == j) for j in range(k)] for i in range(k)):
            raise ValueError("G must contain a systematic basis")
        if any(h[i][k:] != [int(i == j) for j in range(r)] for i in range(r)):
            raise ValueError("H must contain the full-rank parity block")
        if any(sum(a * b for a, b in zip(h_row, g_row, strict=True)) % 2 for h_row in h for g_row in g):
            raise ValueError("The generator is outside the parity-check kernel")
        columns = [sum(h[row][col] << row for row in range(r)) for col in range(n)]
        singles = set(columns)
        pairs = [a ^ b for a, b in combinations(columns, 2)]
        if 0 in singles or len(singles) != n or any(code == 0 or code in singles for code in pairs):
            raise ValueError(f"Weight-zero, -one or -two syndromes conflict for {name}")
        triples = [a ^ b ^ c for a, b, c in combinations(columns, 3)]
        aliases = sum(code in singles for code in triples)
        results[name] = {"dimensions_nkr": [n, k, r], "correctable_one_bit_masks": len(singles),
                         "detectable_two_bit_masks": len(pairs), "tested_three_bit_masks_in_matrix": len(triples),
                         "three_bit_syndromes_aliasing_single_bit": aliases,
                         "minimum_distance": 4 if aliases else None}
    return results


def timing_pass(p, kind):
    if p is None:
        return None
    slacks = [p[f"{kind}_{field}"] for field in ("wns_ns", "tns_ns", "violations")]
    return None if None in slacks else slacks[0] >= 0 and slacks[1] == 0 and slacks[2] == 0


def window_record(case, identity, status, name, corner):
    op_dir = case / name
    vectors = "".join(workload_vectors(identity["architecture"], name)).encode("ascii")
    if (op_dir / "vectors.txt").read_bytes() != vectors:
        raise ValueError(f"Vectors differ from the declared stream in {op_dir}")
    simulation = validate_simulation(op_dir, name, status["simulation_exit"][name])
    if (simulation is not None) != (name in status["qualified_simulations"]):
        raise ValueError(f"Simulation classification differs from the receipt for {op_dir}")
    corner_dir = case / corner
    lib_file = corner_dir / "libraries.sha256"
    expected_libraries = dict(corners(identity["platform"]))[corner]["libraries"]
    expected = "".join(f"{sha}  platforms/{identity['platform']}/{path}\n" for path, sha in expected_libraries.items())
    if lib_file.read_text(encoding="ascii") != expected:
        raise ValueError(f"Liberty identities differ for {corner_dir}")
    receipt, transcript = corner_dir / f"{name}.exit", corner_dir / f"{name}.log"
    code = int(receipt.read_text(encoding="ascii")) if receipt.is_file() else None
    power = None
    if code == 0:
        batch = (corner_dir / "replay.log").read_text(encoding="utf-8", errors="replace")
        if any(f"platforms/{identity['platform']}/{path}: OK" not in batch for path in expected_libraries):
            raise ValueError(f"Liberty checksums were not verified for {corner_dir}")
        units = PARENT_CONTRACT["platform"][identity["platform"]]["time_unit"]
        power = report(transcript.read_text(encoding="utf-8", errors="replace"), units)
    coverage = None
    if power and None not in (power["annotated_pins"], power["unannotated_pins"]):
        annotated = power["annotated_pins"]
        total_pins = annotated + power["unannotated_pins"]
        coverage = annotated / total_pins if total_pins else None
    checked = simulation is not None and coverage is not None and coverage >= EXECUTION["minimum_vcd_pin_coverage"]
    setup, hold = (timing_pass(power, field) for field in ("setup", "hold"))
    # Keep power diagnostics even for rows outside the admitted decision domain.
    available = checked and setup is True and hold is True and identity["route_markers"] == 0
    energy = None
    if available and simulation["completed"]:
        seconds_per_operation = simulation["window_ns"] * 1e-9 / simulation["completed"]
        energy = {component: power[f"{component}_w"] * seconds_per_operation for component in POWER}
    return {"simulation": simulation, "replay_exit": code, "pin_coverage": coverage, "power": power,
            "setup_pass": setup, "hold_pass": hold, "qualified": available, "operation_energy_j": energy}


def normalize(parent_archive, raw):
    cohort = parent_cases(parent_archive)
    receipt = read_json(raw / "run.json")
    if receipt["parent_archive_sha256"] != CONTRACT["parent"]["archive_sha256"]:
        raise ValueError("Parent archive identity differs")
    if set(receipt["control_sha256"]) != set(CONTROLS):
        raise ValueError("Unexpected workload control receipt")
    for name, sha in receipt["control_sha256"].items():
        if digest(raw / "as_executed" / name) != sha or digest(CAMPAIGN / name) != sha:
            raise ValueError(f"Control source bytes differ for {name}")
    cases = []
    with zipfile.ZipFile(parent_archive) as archive, TemporaryDirectory() as temporary:
        for row in cohort:
            case = raw / row["platform"] / row["architecture"]
            original = Path(temporary)
            reference = extract_case(archive, row, original)
            identity, status = read_json(case / "identity.json"), read_json(case / "status.json")
            if identity != reference or any(digest(case / name) != sha for name, sha in reference["inputs_sha256"].items()):
                raise ValueError(f"Workload replay physical identity differs in {case}")
            for corner, settings in corners(identity["platform"]):
                windows = {name: window_record(case, identity, status, name, corner) for name in OPERATIONS}
                signal = all(window["qualified"] for window in windows.values())
                physically_eligible = signal and identity["full_flow_exit"] == 0 and not identity["power_grid_solver_failed"]
                cases.append({**identity, "replay_corner": corner, "corner": settings["corner"],
                              "voltage_v": settings["voltage_v"], "temperature_c": settings["temperature_c"],
                              "window_cohort_qualified": signal, "decision_eligible": physically_eligible,
                              "windows": windows, **UNAVAILABLE})
    return {"campaign": CONTRACT["id"], "contract_sha256": digest(CAMPAIGN / "contract.json"),
            "tool_image": EXECUTION["image"], "simulator": receipt["simulator"],
            "simulator_sha256": receipt["simulator_sha256"], "service": service_proof(), "cases": cases}


def grid_factors():
    spec = CONTRACT["deployment"]
    path = ROOT / spec["grid_source"]
    with path.open(encoding="utf-8", newline="") as stream:
        selected = {row["id"]: row for row in csv.DictReader(stream) if row["id"] in spec["grid_ids"]}
    if set(selected) != set(spec["grid_ids"]):
        raise ValueError("Missing grid scenario")
    for row in selected.values():
        if row["converted_unit"] != "kgCO2e/kWh" or row["classification"] != "OBSERVED":
            raise ValueError("Grid factor unit or source class differs")
    return {key: float(row["converted_value"]) for key, row in selected.items()}, digest(path)


def scenario(case, mix, seconds, rate, utilization, grid, idle):
    if not case["window_cohort_qualified"]:
        return None
    windows = case["windows"]
    energy = {key: windows[key]["operation_energy_j"]["total"] for key in ACTIVE}
    idle_power = windows[idle]["power"]["total_w"]
    mean = math.fsum(fraction * energy[key] for key, fraction in mix.items())
    interval = deployment(seconds, utilization, rate, grid, mix)
    count = math.fsum(interval.operation_counts.values())
    active_j = count * mean
    idle_j = (seconds - interval.active_seconds) * idle_power
    carbon = interval.carbon_kg(energy, idle_power)
    if not math.isclose(carbon, (active_j + idle_j) * grid / 3.6e6, rel_tol=1e-12):
        raise ValueError("Independent operational carbon arithmetic differs")
    return {"active_j_per_service": mean, "clocked_idle_w": idle_power, "active_j": active_j,
            "idle_j": idle_j, "completed_requests": count, "operational_kgco2e": carbon,
            "operational_gco2e_per_billion_requests": carbon * 1e12 / count}


def allocate(budget, operational):
    return budget - operational if operational <= budget else None


def analyze(table):
    spec = CONTRACT["deployment"]
    seconds = spec["years"] * 365.25 * 86_400
    rate = 1e9 / EXECUTION["clock_period_ns"]
    grids, grid_sha256 = grid_factors()
    reference = (spec["reference_utilization"], grids[spec["nominal_grid"]], IDLE[0])
    sweep = list(product(spec["utilizations"], grids.values(), spec["idle_anchors"]))
    cohorts = {}
    for case in table["cases"]:
        key = case["platform"], case["replay_corner"]
        cohorts.setdefault(key, {})[case["architecture"]] = case
    comparisons = []
    for (platform, corner), family in cohorts.items():
        complete = all(case["window_cohort_qualified"] for case in family.values())
        delta_energy = {}
        if complete:
            extended, hsiao = [family[name]["windows"] for name in CASE_NAMES]
            delta_energy = {key: hsiao[key]["operation_energy_j"]["total"] - extended[key]["operation_energy_j"]["total"]
                            for key in ACTIVE}
        delta_encode, delta_decode = delta_energy.get("encode"), delta_energy.get("decode_clean")
        crossover = None
        if None not in (delta_encode, delta_decode) and delta_encode * delta_decode < 0:
            crossover = -delta_decode / (delta_encode - delta_decode)
        mixes = {}
        for workload, mix in CONTRACT["workload_mixes"].items():
            records, costs, burdens = {}, {}, {}
            for name, case in family.items():
                base = scenario(case, mix, seconds, rate, *reference)
                if base is None:
                    records[name] = None
                    continue
                samples = [scenario(case, mix, seconds, rate, *point)["operational_kgco2e"] for point in sweep]
                records[name] = {**base, "operational_range_kgco2e": [min(samples), max(samples)],
                                 "reference_max_embodied_kgco2e": {str(b): allocate(b, base["operational_kgco2e"])
                                                                   for b in spec["budget_examples_kg"]},
                                 "robust_max_embodied_kgco2e": {str(b): allocate(b, max(samples))
                                                                for b in spec["budget_examples_kg"]}}
                if case["decision_eligible"] and case["stdcell_area_um2"] is not None:
                    costs[name] = (case["stdcell_area_um2"], base["active_j_per_service"], base["clocked_idle_w"])
                    burdens[name] = samples
            tie = tie_range = None
            if set(burdens) == set(CASE_NAMES):
                e, h = [records[name]["operational_kgco2e"] for name in CASE_NAMES]
                tie = e - h
                differences = [a - b for a, b in zip(*(burdens[name] for name in CASE_NAMES), strict=True)]
                tie_range = [min(differences), max(differences)]
            mixes[workload] = {"architecture": records, "primary_pareto": list(pareto_front(costs)) if costs else [],
                               "extra_hsiao_embodied_to_tie_kgco2e": tie,
                               "extra_hsiao_embodied_to_tie_range_kgco2e": tie_range}
        comparisons.append({"platform": platform, "corner": corner, "delta_hsiao_minus_extended_energy_j": delta_energy,
                            "encode_fraction_at_clean_decode_crossover": crossover,
                            "comparison_status": "PRIMARY" if all(case["decision_eligible"] for case in family.values())
                            else "DIAGNOSTIC", "mixes": mixes})
    return {"campaign": CONTRACT["id"], "deployment_seconds": seconds, "active_service_rate_hz": rate,
            "source_sha256": grid_sha256, "grid_kgco2e_per_kwh": grids, "reference_utilization": reference[0],
            "reference_grid": spec["nominal_grid"], "reference_idle_anchor": reference[2],
            "scenarios_per_case_and_mix": len(sweep), **UNAVAILABLE, "comparisons": comparisons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent_archive", type=Path)
    parser.add_argument("raw", type=Path, help="Directory of detached workload evidence")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true")
    action.add_argument("--output", type=Path)
    args = parser.parse_args()
    normalized = normalize(args.parent_archive, args.raw)
    results = {"workload_results.json": normalized, "deployment_results.json": analyze(normalized)}
    if args.check:
        for name, derived in results.items():
            if read_json(CAMPAIGN / name) != derived:
                parser.error(f"Derived results differ from {name}")
        windows = sum(window["qualified"] for case in normalized["cases"] for window in case["windows"].values())
        print(f"Verified {windows} qualified corner-windows across {len(normalized['cases'])} case/corner pairs")
    else:
        args.output.mkdir(parents=True, exist_ok=True)
        for name, derived in results.items():
            write_json(args.output / name, derived)


if __name__ == "__main__":
    main()
