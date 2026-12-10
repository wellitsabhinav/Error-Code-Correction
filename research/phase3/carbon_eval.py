"""Apply the Phase II+ lifecycle equations to matched Phase III measurements."""

import csv
from dataclasses import dataclass

from common import REPO, digest, read_json
from research.phase2_plus.lifecycle import (
    SECONDS_PER_YEAR, Wafer, act_cpa_kg, deployment, embodied_kg, pj_to_j, um2_to_mm2, wafer_area_mm2,
)

SOURCES = REPO / "research/phase2_plus/sustainability/sources.csv"
ASSUMPTIONS = SOURCES.with_name("scenario_assumptions.yaml")


@dataclass(frozen=True)
class Profile:
    name: str
    utilization: float
    years: int
    grid: str
    wafer: str
    geometry: str | None = None
    held_out: bool = False


PROFILES = (
    Profile("nominal", 0.25, 5, "grid_mid", "tsmc8_2025"),
    Profile("low_use_clean_grid", 0.01, 1, "grid_low", "tsmc8_2020", "dense-layout", True),
    Profile("higher_use_carbon_intense", 0.75, 10, "grid_high", "tsmc8_2023", "larger-low-yield", True),
)


def simulate(physical, activity):
    with SOURCES.open(encoding="utf-8", newline="") as stream:
        sources = {row["id"]: row for row in csv.DictReader(stream)}
    assumptions = read_json(ASSUMPTIONS)
    sensitivity = {row["id"]: row for row in assumptions["sensitivity"]["joint_manufacturing_points"]}
    rows = []
    any_workload = {"uniform", "mix_interleaved", "read_dominated", "write_dominated", "bursty"}
    for identity, values in sorted(activity.items()):
        if identity not in physical:
            continue
        route = physical[identity]
        idle_row = values.get("idle", {})
        idle = idle_row.get("results", {}).get("B", {}).get("idle_w")
        if (route["eligibility"] != "ADMITTED" or route["clock_period_ns"] != 10.0
                or route["latency_cycles"] != 1 or idle is None):
            continue
        for case in sorted(any_workload & values.keys()):
            power = values[case]
            method = power["results"].get("B", {})
            energy = method.get("energy_pj")
            if method.get("eligibility") != "ADMITTED" or energy is None:
                continue
            scoreboard = power["scoreboard"]
            count = (scoreboard["completed_writes"] + scoreboard["completed_reads"]
                     if power["config"]["exclusive"] else scoreboard["completed_pairs"])
            rate_in_measured_batch = count / (power["workload"]["window_ps"] * 1e-12)
            for profile in PROFILES:
                geometry = sensitivity.get(profile.geometry, {})
                wafer_controls = assumptions["wafer_model"] | geometry
                wafer_controls = {key: wafer_controls[key] for key in
                                  ("edge_mm", "scribe_mm", "die_yield", "aspect_ratio")}
                proxy = sources[profile.wafer]
                wafer = Wafer(float(proxy["converted_value"]), float(proxy["wafer_diameter_mm"]), **wafer_controls)
                grid = float(sources[profile.grid]["converted_value"])
                parent = geometry.get("parent_die_mm2", assumptions["parent_die_mm2"])
                effective = um2_to_mm2(route["area_um2"]) / geometry.get(
                    "effective_area_utilization", assumptions["effective_area_utilization"])
                interval = deployment(profile.years * SECONDS_PER_YEAR, profile.utilization,
                                      rate_in_measured_batch, grid, {"measured_batch": 1.0})
                operational = interval.carbon_kg({"measured_batch": pj_to_j(energy)}, idle)
                fixed = embodied_kg(wafer, "fixed", parent, effective)
                for model in assumptions["allocation_models"]:
                    manufacturing = embodied_kg(wafer, model, parent, effective)
                    cpa = wafer.kg_per_wafer / wafer_area_mm2(wafer.diameter_mm, wafer.edge_mm) * 100
                    act_area = {"fixed": parent, "allocated": effective, "marginal": parent + effective}[model]
                    rows.append({
                        "evidence_class": "CONDITIONAL_CARBON_SCENARIO", "eligibility": "CONDITIONAL",
                        "physical_identity": identity, "candidate_id": route["candidate_id"],
                        "workload": case, "operation_boundary": route["operation_boundary"],
                        "payload_bits": route["payload_bits"], "codeword_bits": route["codeword_bits"],
                        "seed": route["seed"], "profile": profile.name, "scenario_held_out": profile.held_out,
                        "model": model, "energy_pj": energy, "idle_w": idle,
                        "grid_source_id": profile.grid, "wafer_source_id": profile.wafer,
                        "grid_kg_co2e_per_kwh": grid, "external_active_batch_utilization": profile.utilization,
                        "observed_workload_utilization": power["workload"]["utilization"],
                        "lifetime_years": profile.years, "parent_die_mm2": parent,
                        "effective_ecc_mm2": effective, "operational_kg_co2e": operational,
                        "fixed_parent_manufacturing_kg_co2e": fixed,
                        "allocated_embodied_kg_co2e": manufacturing if model == "allocated" else None,
                        "marginal_manufacturing_kg_co2e": manufacturing - fixed if model == "marginal" else None,
                        "manufacturing_kg_co2e": manufacturing, "lifecycle_kg_co2e": operational + manufacturing,
                        "act_area_proxy_lifecycle_kg_co2e": (
                            operational + act_cpa_kg(act_area, cpa, wafer.die_yield)),
                        "unit": "kgCO2e per modeled deployment of the stated ECC boundary",
                        "artifact_reference": f"activity/{identity}/{case}/record.json",
                        "source_registry_sha256": digest(SOURCES), "scenario_model_sha256": digest(ASSUMPTIONS),
                    })
    return rows
