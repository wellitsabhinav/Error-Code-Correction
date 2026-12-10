"""Compare energy-only and nominal-carbon promotion from the same mapped shortlist."""

import argparse
import csv
import json
from pathlib import Path

from campaign import candidate_job, checkpoint, prepare
from carbon_eval import ASSUMPTIONS, PROFILES, SOURCES
from common import DEFAULT_RAW, digest, read_json, state, worker_lock
from research.phase2_plus.lifecycle import (
    SECONDS_PER_YEAR, Wafer, deployment, embodied_kg, pj_to_j, um2_to_mm2,
)
from screen import SEARCH


def promote(root, route):
    space = prepare(root)
    plan = read_json(root / "design/frozen-route-plan.json")
    by_energy = sorted(space.features, key=lambda ident: (
        space.features[ident]["switching_proxy"], space.features[ident]["graph_xor_count"], ident))
    shortlist = by_energy[:SEARCH["per_strategy_synthesis"]]
    prior = {row["candidate_id"] for row in read_json(root / "design/optimization-progress.json")
             if row["phase"] == "mapped"}
    if len(prior | set(shortlist)) > SEARCH["synthesis_limit"]:
        raise RuntimeError("The shared energy-only shortlist would exceed the total mapping cap")
    checkpoint(root / "design" / "supplemental-shortlist.json", {
        "shared_candidate_generation": len(space.candidates),
        "ordered_candidate_ids": shortlist, "per_method_synth": len(shortlist),
        "per_method_route": 1, "eligibility": "SCREENING_ONLY",
    })
    rows = {ident: candidate_job(root, space.candidates[ident], "synth") for ident in shortlist}
    eligible = [ident for ident in shortlist if rows[ident]["eligibility"] == "SCREENING_ONLY"
                and rows[ident]["zero_wire_setup_hold_ns"].get("max", -1) >= 0]
    if not eligible:
        raise RuntimeError("No mapped candidate passes the common screening gate")
    anchor = plan["route_choices"]["B3"]
    activity = root / "activity" / f"route-{anchor}-seed17-10ns"
    active = read_json(activity / "uniform/record.json")
    idle = read_json(activity / "idle/record.json")
    if active["status"] != "ADMITTED" or idle["status"] != "ADMITTED":
        raise RuntimeError("The B3 development calibration has no admitted Method B pair")

    with SOURCES.open(encoding="utf-8", newline="") as stream:
        sources = {row["id"]: row for row in csv.DictReader(stream)}
    assumptions = read_json(ASSUMPTIONS)
    profile = PROFILES[0]
    source = sources[profile.wafer]
    wafer = Wafer(float(source["converted_value"]), float(source["wafer_diameter_mm"]), **assumptions["wafer_model"])
    interval = deployment(profile.years * SECONDS_PER_YEAR, profile.utilization,
                          active["scoreboard"]["completed_pairs"] / (active["workload"]["window_ps"] * 1e-12),
                          float(sources[profile.grid]["converted_value"]), {"concurrent": 1.0})
    anchor_area = read_json(root / "eda" / f"synth-{anchor}-seed17-10ns/record.json")["mapped_area_um2"]
    anchor_route = read_json(root / "eda" / f"route-{anchor}-seed17-10ns/record.json")
    base_score = space.features[anchor]["switching_proxy"]
    estimates = {}
    for ident in eligible:
        energy = active["results"]["B"]["energy_pj"] * space.features[ident]["switching_proxy"] / base_score
        area = rows[ident]["mapped_area_um2"] * anchor_route["area_um2"] / anchor_area
        effective = um2_to_mm2(area) / assumptions["effective_area_utilization"]
        manufacturing = embodied_kg(wafer, "allocated", assumptions["parent_die_mm2"], effective)
        operational = interval.carbon_kg({"concurrent": pj_to_j(energy)}, idle["results"]["B"]["idle_w"])
        estimates[ident] = {"estimated_energy_pj": energy, "estimated_area_um2": area,
                            "estimated_allocated_lifecycle_kg": operational + manufacturing}
    choices = {
        "B8_energy_only": min(eligible, key=lambda i: (estimates[i]["estimated_energy_pj"],
                                                      estimates[i]["estimated_area_um2"], i)),
        "nominal_carbon_promotion": min(eligible, key=lambda i: (estimates[i]["estimated_allocated_lifecycle_kg"], i)),
    }
    result = {
        "choices": choices, "estimates": estimates, "source_registry_sha256": digest(SOURCES),
        "anchor_workload_sha256": digest(activity / "uniform/record.json"), "used_held_out_evidence": False,
        "per_method_mapped_evaluations": len(shortlist), "per_method_route_evaluations": 1,
        "boundary": "Supplemental equal-budget promotion using one common shortlist and development calibration",
    }
    checkpoint(root / "design" / "supplemental-route-plan.json", result)
    print("Supplemental promotions " + json.dumps(choices), flush=True)
    initial = {ident for ident in plan["route_choices"].values() if ident}
    if route:
        for ident in sorted(set(choices.values()) - initial):
            candidate_job(root, space.candidates[ident], "route", group="supplemental-promotion")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    cli.add_argument("--route", action="store_true")
    opts = cli.parse_args()
    root = opts.raw.resolve()
    state(root)
    with worker_lock(root):
        promote(root, opts.route)


if __name__ == "__main__":
    main()
