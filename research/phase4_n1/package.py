"""Publish or verify compact Phase IV-N1 derivations from the archived run."""

import argparse
import csv
import hashlib
import io
import json
import math

from preflight import (CAMPAIGN, CONTRACT_FILE, HERE, PHYSICAL, PARENT, RAW, SCREEN_RAW, check_campaign,
                       digest, read_json, verified)
from evidence import Archive, MANIFEST
from optimize import candidate_selection
from research.phase4_n1.screen import (compare, context, controls_for_boundary_bias, observe,
                                      replay_directory, weights)

STOP = "NO_GO_BEFORE_CANDIDATE_RTL"
GATED = "GATED_BY_NO_GO"
SCREEN = "D1_MATCHED_PARITY_CAPACITANCE_PROXY"
CONTROL = "PHASE3_ADMITTED_METHOD_B"
LIMIT = "Matched candidate entry/exit, inactive power and physical cost are unavailable"
ALLOCATION = ("fixed_parent_die", "proportional_block_area", "actual_marginal_die_growth")


def render_csv(rows):
    rows = list(rows)
    if not rows:
        raise ValueError("The declared table has no records")
    header = dict.fromkeys(key for row in rows for key in row)
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(header), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def placement(control):
    route = control["route"]
    return {
        "physical_identity": control["job"],
        "placement_identity": route["global_placement_semantic_sha256"],
        "routed_odb_sha256": digest(control["files"]["6_final.odb"]),
    }


def cost_matrix(controls, observations, candidates):
    common = {
        "technology": PHYSICAL["platform"], "pvt": PHYSICAL["pvt"],
        "units": "batch and boundary energy pJ, power W, area um2, timing ns, carbon kgCO2e",
        "isolation_entry_energy_pj": None, "isolation_exit_energy_pj": None,
        "active_operation_energy_pj": None, "inactive_state_power_w": None,
        "conditional_leakage_w": None, "clocked_idle_power_w": None,
        "clock_power_w": None, "internal_power_w": None, "switching_power_w": None,
        "batch_energy_pj_per_completed_op": None, "stdcell_area_um2": None, "die_outline_um": None,
        "setup_wns_ns": None, "hold_wns_ns": None, "sequential_cells": None,
        "timing_eligibility": None, "isolation_control_overhead_um2": None,
        "retention_hardware_overhead_um2": None, "manufacturing_kgco2e": None,
        "operational_kgco2e": None, "scoped_lifecycle_kgco2e": None,
    }
    rows = []
    for case, obs in observations.items():
        if "metadata" not in obs:
            continue
        for name, result in obs["modeled_controls"].items():
            control = controls[name]
            route = control["route"]
            idle = result["idle_w"]
            rows.append(common | placement(control) | {
                "candidate_id": name if name != "D1" else "D1/B0",
                "workload_id": case, "workload_sha256": obs["metadata"]["logical_workload_sha256"],
                "clamp_hex": "0x000000000000000000" if name == "D1" else None,
                "measurement_method": "Phase III independent routed Method B receipt",
                "source_provenance": "phase3/" + obs["method_b_receipts"][name],
                "evidence_class": CONTROL, "batch_energy_pj_per_completed_op": result["energy_pj"],
                "clocked_idle_power_w": idle, "full_window_leakage_w": result["leakage_w"],
                "clock_power_w": result["power_groups"]["Clock"]["total_w"],
                "internal_power_w": result["internal_w"], "switching_power_w": result["switching_w"],
                "stdcell_area_um2": route["area_um2"], "die_outline_um": json.dumps(route["die_outline_um"]),
                "sequential_cells": route["routed_sequential_count"],
                "setup_wns_ns": route["setup_wns_ns"], "hold_wns_ns": route["hold_wns_ns"],
                "timing_eligibility": route["eligibility"],
            })
    for candidate in candidates:
        label, clamp = candidate["candidate_id"], candidate["clamp_hex"]
        if label == "D0":
            continue
        rows.append(common | {
            "candidate_id": label, "physical_identity": None, "placement_identity": None,
            "reference_physical_identity": controls["D1"]["job"],
            "workload_id": "pooled_development",
            "workload_sha256": None, "clamp_hex": "0x" + clamp if clamp is not None else None,
            "conditional_leakage_w": candidate["development_conditional_leakage_w"],
            "boundary_parity_switching_proxy_pj": candidate["development_transition_proxy_pj"],
            "measurement_method": "fixed D1 decoder mapping independent Liberty and matched SPEF plus pin loads",
            "source_provenance": "phase4_n1/screen-v2/selection.json",
            "evidence_class": (SCREEN if clamp is not None else "NO_CANDIDATE_PHYSICAL_EVIDENCE"),
            "timing_eligibility": "UNTESTED" if label != "B0" else "PROXY_ONLY_SEE_ARCHIVED_D1",
        })
    return rows


def boundary_matrix(observations):
    result = []
    for workload, observation in observations.items():
        for side, row in observation["side"].items():
            result.append({"workload": workload, "side": side, **row["events"],
                           **{key: value for key, value in row.items() if key not in ("events", "node_probabilities")}})
    return result


def switch_matrix(observations):
    for workload, observation in observations.items():
        for control, rows in observation["observed_switching"].items():
            for row in rows:
                yield {"workload": workload, "control": control, **row}


def outputs():
    campaign = check_campaign(require_time=False)
    selection_path = SCREEN_RAW / "selection.json"
    development_path = SCREEN_RAW / "development.json"
    held_out_path = SCREEN_RAW / "held_out.json"
    superseded_path = SCREEN_RAW / "superseded_pass.json"
    selection = read_json(selection_path)
    if selection["inactive_cycles"] <= 0:
        raise ValueError("Joint optimization requires the declared inactive duration")
    for name, sha in read_json(superseded_path)["artifacts"].items():
        verified(RAW / name, sha)
    for name, sha in selection["analysis_source_sha256"].items():
        verified(HERE / name, sha)
    for name, sha in selection["rtl_artifacts"].items():
        verified(RAW / name, sha)
    verified(MANIFEST, selection["parent_manifest_sha256"])
    development = read_json(verified(development_path, selection["development_sha256"]))
    held_out = read_json(held_out_path)
    observations = development["observations"] | held_out["observations"]
    candidates = selection["candidates"]
    decisions = {row["candidate_id"]: row for row in candidates}
    archive = Archive()
    controls = {name: archive.control(name) for name in PHYSICAL["controls"]}
    qualification_path, = RAW.glob("s00-*/qualification.json")
    qualification = read_json(qualification_path)
    for file, sha in qualification["artifacts"].items():
        verified(qualification_path.parent / file, sha)
    replay_dev = replay_directory("development")
    replay_held = replay_directory("held_out")
    idle = observations["idle"]["standby_validation"]
    formal = {}
    for name, control in controls.items():
        identity = control["route"]["spec"]["qualification"]
        reference = identity["formal_artifact_reference"]
        proof = read_json(verified(PARENT / reference, identity["formal_receipt_sha256"]))
        if (proof["status"], proof["clean_mask_count"], proof["single_mask_count"], proof["double_mask_count"],
                proof["rtl_sha256"]) != ("PASS", 1, 72, 2556, identity["rtl_sha256"]):
            raise ValueError(f"Unexpected parent formal status or service universe: {name}")
        formal[name] = {"receipt": reference, "receipt_sha256": identity["formal_receipt_sha256"],
                        "status": proof["status"], "mask_counts": [1, 72, 2556],
                        "rtl_sha256": proof["rtl_sha256"]}
    evidence = {
        "campaign": campaign, "decision": STOP, "new_routes": 0, "new_candidate_formal_proofs": 0,
        "parent_manifest_sha256": digest(MANIFEST), "contract_sha256": digest(CONTRACT_FILE),
        "physical_controls": {name: placement(control) | {"receipt": control["receipt"]}
                              for name, control in controls.items()},
        "inherited_formal": formal,
        "s00_static_agreement": qualification["static_opensta_agreement"],
        "s00_d1_idle_agreement": idle,
        "rtl_coefficients": selection["coefficients"], "optimizer_check": selection["optimizer_check"],
        "development_workloads": selection["development_workloads"],
        "development_inactive_cycles": selection["inactive_cycles"],
        "selection_raw_sha256": digest(selection_path),
        "comparison": {
            "C1_equals_B7": decisions["C1"]["clamp_hex"] == decisions["B7"]["clamp_hex"],
            "B6_equals_B4": decisions["B6"]["clamp_hex"] == decisions["B4"]["clamp_hex"],
            "best_C1_development_proxy": max(
                (row for row in development["comparison"] if row["candidate_id"] == "C1"),
                key=lambda row: row["proxy_saving_fraction_of_parent_total_percent"]),
            "worst_C1_held_out_proxy": min(
                (row for row in held_out["comparison"] if row["candidate_id"] == "C1"
                 and row["proxy_saving_fraction_of_parent_total_percent"] is not None),
                key=lambda row: row["proxy_saving_fraction_of_parent_total_percent"]),
        },
        "gates": {
            "N1-G00": "CONFIRMED_BOUNDARY_ACTIVITY", "N1-G01": "VERIFIED_LINEAR_FORMS",
            "N1-G02": "FROZEN_EQUAL_BUDGET_SEARCH", "N1-G03": "STOP_BEFORE_RTL",
            **dict.fromkeys(("N1-G04", "N1-G05", "N1-G06", "N1-G07"), GATED),
            "S00": "QUALIFIED_STATIC_LEAKAGE", "S01": "ARCHIVED_CONTROLS_AND_SCREENING",
            "S02": "QUALIFIED_COMPONENTS_ONLY", "S03": "NO_DISTINCT_SUSTAINABILITY_SELECTION",
            "S04": "ANALYTICAL_ONLY", **dict.fromkeys(("S05", "S06", "S07"), GATED),
            "S08": STOP,
        },
        "raw_artifacts": {path.relative_to(RAW).as_posix(): digest(path)
                          for path in (RAW / "campaign.json", selection_path, development_path, held_out_path,
                                       superseded_path, qualification_path, replay_dev / "replay.json",
                                       replay_held / "replay.json")},
    }
    blocked = {"status": GATED, "evidence_class": "UNAVAILABLE", "reason": LIMIT}
    crossovers = [{"candidate_a": "C1", "candidate_b": other,
                   "transition_delta_pj": None, "inactive_delta_w": None,
                   "crossover_ns": None, "measured_below_and_above": None, **blocked}
                  for other in ("B0", "B2", "B3", "B5", "B6", "B7")]
    lifecycle = [{"architecture": "C1", "comparison": control, "allocation": assumption,
                  "deployment_scenario_id": None, "lifecycle_kgco2e": None,
                  "lifecycle_kgco2e_per_billion_ops": None, "rank": None, "dominates": None, **blocked}
                 for assumption in ALLOCATION for control in ("B0", "B3", "B5", "B6", "B7", "B8")]
    regret = [{"candidate_id": "C1", "allocation": assumption, "feasible_reference_id": None,
               "regret_kgco2e": None, "worst_case_penalty_kgco2e": None, "ranking_agreement": None,
               "ranking_reversal": None, **blocked} for assumption in ALLOCATION]
    objective = [row | {
        "evidence_class": (SCREEN if row["clamp_hex"] is not None else "UNAVAILABLE_FOR_FIXED_VECTOR_OBJECTIVE"),
        "physical_lifecycle_selection": None, "physical_lifecycle_kgco2e": None,
        "source_provenance": "phase4_n1/screen-v2/selection.json",
    } for row in candidates]
    qualified_rows = [row | {"measurement_method": "pinned OpenSTA static input duties and independent Liberty"}
                      for row in qualification["rows"]]
    qualified_rows.append({
        "cell": "D1 decoder downstream combinational cone", "instance": idle["d1_combinational_cells"],
        "independent_leakage_w": idle["liberty_evaluator_w"], "opensta_leakage_w": idle["opensta_replay_w"],
        "status": "PASS" if math.isclose(idle["liberty_evaluator_w"], idle["opensta_replay_w"], rel_tol=1e-5)
                  else "MISMATCH", "pvt": PHYSICAL["pvt"], "liberty_sha256": PHYSICAL["liberty_sha256"],
        "source": f"{replay_held.name}/idle.rpt", "source_sha256": digest(replay_held / "idle.rpt"),
        "measurement_method": "matched Method B clocked idle and independent settled Liberty",
    })
    compared = development["comparison"] + held_out["comparison"]
    measured = {name: row for name, row in observations.items() if "side" in row}
    tables = {
        "boundary_opportunity.csv": boundary_matrix(measured),
        "boundary_switching.csv": switch_matrix(measured),
        "clamp_screening.csv": compared,
        "sustainability_cost_matrix.csv": cost_matrix(controls, observations, candidates),
        "sustainability_decision_matrix.csv": lifecycle,
        "state_dependent_power_qualification.csv": qualified_rows,
        "idle_duration_crossover.csv": crossovers,
        "carbon_selection_regret.csv": regret,
        "sustainability_objective_comparison.csv": objective,
    }
    files = {name: render_csv(rows) for name, rows in tables.items()}
    evidence["table_sha256"] = {name: hash_text(value) for name, value in files.items()}
    files["manifest.json"] = json.dumps(evidence, indent=2, sort_keys=True) + "\n"
    return files


def hash_text(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def recompute():
    study = context()
    selection = read_json(SCREEN_RAW / "selection.json")
    for stage in ("development", "held_out"):
        cases = observe(study, stage)
        if stage == "development":
            candidates, inactive = candidate_selection(study.archive, (row["trace"] for row in cases.values()),
                                                       weights(study, "decoder"), study.standby[0])
            if candidates != selection["candidates"] or inactive != selection["inactive_cycles"]:
                raise ValueError("Recomputed development selection differs from the frozen result")
        else:
            blocked, _, _ = study.archive.trace("mix_blocked", study.controls)
            cases.update(controls_for_boundary_bias(blocked))
        comparison = compare(study, cases, selection["candidates"])
        for case in cases.values():
            del case["trace"]
        if read_json(SCREEN_RAW / f"{stage}.json") != {"observations": cases, "comparison": comparison}:
            raise ValueError(f"Recomputed {stage} evidence differs from the archived result")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true", help="Write new Phase IV derived tables")
    parser.add_argument("--recompute", action="store_true", help="Re-evaluate raw workloads without writing")
    args = parser.parse_args()
    for name, contents in outputs().items():
        path = CAMPAIGN / name
        if args.publish and not path.exists():
            path.write_text(contents, encoding="utf-8", newline="\n")
        elif path.read_bytes() != contents.encode("utf-8"):
            raise ValueError(f"Derived table differs: {name}")
    if args.recompute:
        recompute()
    print("Phase IV campaign package verified")
