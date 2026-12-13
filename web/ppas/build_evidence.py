#!/usr/bin/env python3
"""Project existing GREENS evidence into compact, browser-readable cohorts."""

import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from workbench import macro_metadata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OPEN = "campaigns/open_node_ecc_workload_ppas_r1"
RECOVERY = "campaigns/gf180_pdn_recovery_r1"
FAMILY = "campaigns/ecc_family_stack_r1"
ISCAS = "experiments/iscas/generated"
STUDY = "campaigns/iscas_sustainability_extension/green_v3_3_activity_complete_e5"
PARENT = "campaigns/iscas_sustainability_extension/green_v3_2_matched_openram_orfs_validation"
MACROS = ("campaigns/iscas_sustainability_extension/memory_compiler/"
          "gate3_attempt09_sram22_residual_interface_drv_and_provenance_closure")
PLATFORMS = {"asap7": "ASAP7", "sky130hd": "SKY130HD", "ihp-sg13g2": "IHP SG13G2", "gf180": "GF180MCU"}
SCHEMES = {
    "extended_hamming": ("Extended Hamming", 72, "w1-correct-w2-detect"),
    "hsiao": ("Hsiao SECDED", 72, "w1-correct-w2-detect"),
    "bch78": ("Shortened BCH t=2", 78, "w1-w2-correct"),
    "polar128": ("Polar BEC hard decoder", 128, "w1-correct-w2-detect"),
}


def sha256(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def rows(path):
    with (ROOT / path).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def case(key, source, identity, *, source_digest=None, **metrics):
    label, bits, service = SCHEMES[key]
    return {
        "id": key, "label": label, "storedBits": bits, "service": service,
        "source": source, "sha256": source_digest or sha256(source), "identity": identity,
        **metrics,
    }


def priced_windows(windows, mapping, expected):
    energies = {}
    for operation, native in mapping.items():
        window = windows.get(native, {})
        energy = (window.get("operation_energy_j") or {}).get("total")
        if energy is not None and window.get("qualified") is True:
            sim = window["simulation"]
            if sim["completed"] != expected or not math.isclose(
                energy, window["power"]["total_w"] * sim["window_ns"] * 1e-9 / sim["completed"], rel_tol=1e-12,
            ):
                raise ValueError(f"Window denominator or energy differs: {native}")
            energies[operation] = energy
        else:
            energies[operation] = None
    idle = {name: windows.get(f"idle_{name}", {}) for name in ("zero", "pattern")}
    idle_watts = {
        name: row["power"]["total_w"] if row.get("qualified") is True else None for name, row in idle.items()
    }
    valid = (
        all(windows.get(name, {}).get("qualified") is True for name in (*mapping.values(), "idle_zero", "idle_pattern"))
        and all(value is not None for value in (*energies.values(), *idle_watts.values()))
    )
    return energies, idle_watts, valid


def cohort(key, platform, label, campaign, clock, condition, **data):
    return {
        "id": key, "platform": PLATFORMS[platform], "label": label, "campaign": campaign,
        "condition": condition, "clockNs": clock, "requestMHz": 1000 / clock, "payloadBits": 64,
        "boundary": "registered-codec", "depthWords": None, "latencyCycles": 1, "candidates": [], **data,
    }


def family_cohorts():
    source = f"{FAMILY}/results.json"
    result, contract = read(source), read(f"{FAMILY}/contract.json")
    if result["contract_sha256"] != sha256(f"{FAMILY}/contract.json"):
        raise ValueError("Cross-stack contract identity differs")
    digest = sha256(source)
    groups = {}
    timings = defaultdict(list)
    for row in result["timing_sensitivity"]["records"]:
        timing = row.get("timing") or {}
        timings[(row["platform"], row["view"])].append({
            "candidate": row["candidate"], "clockNs": row["timing_target_ns"],
            "corner": row["corner"], "setupNs": timing.get("setup_wns_ns"),
            "holdNs": timing.get("hold_wns_ns"), "holdViolations": timing.get("hold_violations"),
        })
    for row in result["layouts"]:
        platform, view, variant = row["platform"], row["view"], row["candidate"]
        identity = (platform, view)
        if identity not in groups:
            groups[identity] = cohort(
                f"family-{platform}-{view}", platform, f"ECC families · {view}", result["campaign"],
                contract["flow"]["period_ns"],
                f'{row["corner"]} · {row["voltage_v"]} V · {row["temperature_c"]} °C · seed {row["seed"]}',
                timing=timings[identity], source=f"{FAMILY}/README.md",
            )
        if (row["clock_period_ns"], row["seed"]) != (contract["flow"]["period_ns"], contract["flow"]["seed"]):
            raise ValueError("Unexpected family measurement clock or seed")
        windows = row.get("windows") or {}
        energy, idle, activity = priced_windows(
            windows, {"write": "encode", "read": "clean", "correct": "single", "double": "double"},
            contract["verification"]["measured_cycles"],
        )
        exclusions = {
            "TIME_LIMIT": "Layout reached its recorded time limit.",
            "NO_PINNED_FILL_RECIPE": "This tool image has no pinned fill recipe for this stack.",
        }
        status = exclusions.get(row["status"], row["status"])
        holds = [window["power"].get("hold_violations") for window in windows.values() if window.get("power")]
        groups[identity]["candidates"].append(case(
            variant, source, {"platform": platform, "view": view, "candidate": variant,
                              "rtl": row.get("source_sha256"), "toolImage": result["tool_image"]},
            source_digest=digest, routePassed=row["signal_route_pass"] is True, routeMarkers=row["detailed_route_markers"],
            setupNs=row["setup_wns_ns"], holdNs=row["hold_wns_ns"],
            holdViolations=max(holds) if holds and None not in holds else None,
            activityQualified=activity and row["decision_eligible"], areaUm2=row["stdcell_area_um2"],
            energyJ=energy, idleW=idle, status=status, qualifiedSource=row["decision_eligible"],
        ))
    return list(groups.values())


def open_cohorts():
    groups = {}
    for directory, filename in ((OPEN, "workload_results.json"), (RECOVERY, "results.json")):
        source = f"{directory}/{filename}"
        result, contract = read(source), read(f"{directory}/contract.json")
        if result["contract_sha256"] != sha256(f"{directory}/contract.json"):
            raise ValueError(f"Contract identity differs: {directory}")
        recovery = directory == RECOVERY
        flow = contract["flow"] if recovery else contract["execution"]
        for row in result["cases"]:
            platform, view, variant = row["platform"], row["replay_corner"], row["architecture"]
            key = (platform, view)
            if key not in groups:
                label = {"nominal": "SECDED pair · nominal", "ss_fixed_tt_rc": "SECDED pair · slow Liberty",
                         "gf180_nominal_pdn_recovery": "SECDED pair · repaired grid"}[view]
                corner = "TT · repaired grid" if recovery else row["corner"]
                voltage = flow["voltage_v"] if recovery else row["voltage_v"]
                temp = flow["temperature_c"] if recovery else row["temperature_c"]
                seed = flow["seed"] if recovery else row["seed"]
                groups[key] = cohort(
                    f"codec-{platform}-{view}", platform, label, result["campaign"], flow["clock_period_ns"],
                    f"{corner} · {voltage} V · {temp} °C · seed {seed}", source=f"{directory}/README.md",
                )
            energy, idle, activity = priced_windows(
                row["windows"], {"write": "encode", "read": "decode_clean", "correct": "decode_correct", "double": "decode_detect"},
                256 if recovery else flow["window_cycles"],
            )
            powers = [w["power"] for w in row["windows"].values() if w.get("power")]
            status = "FINISHED" if row["decision_eligible"] else "Diagnostic. Original power-grid solve failed."
            groups[key]["candidates"].append(case(
                variant, source, {"platform": platform, "replay": view, "parent": row.get("parent_attempt"),
                                  "inputs": row.get("inputs_sha256", row.get("repaired_sha256")), "toolImage": flow["image"]},
                routePassed=row["route_markers"] == 0, routeMarkers=row["route_markers"],
                setupNs=min(p["setup_wns_ns"] for p in powers), holdNs=min(p["hold_wns_ns"] for p in powers),
                holdViolations=max(p["hold_violations"] for p in powers), activityQualified=activity and row["decision_eligible"],
                areaUm2=row["stdcell_area_um2"], energyJ=energy, idleW=idle, status=status,
                qualifiedSource=row["decision_eligible"],
            ))
    return list(groups.values())


def integrated_cohorts():
    conditions = read(f"{ISCAS}/campaign_conditions.json")
    admitted = rows(f"{ISCAS}/cohort_admission.csv")
    pairs = {(r["seed"], r["operation"]): r for r in rows(f"{ISCAS}/primary_operation_pairs.csv")}
    groups = {}
    mapping = {"write": "WRITE_CLEAN", "read": "READ_CLEAN", "correct": "READ_SINGLE_BIT_ERROR_CORRECT",
               "double": "READ_DOUBLE_BIT_ERROR_DETECT"}
    for row in admitted:
        seed = row["seed"]
        architecture = {"SECDED": "extended_hamming", "HSIAO_SECDED": "hsiao"}[row["architecture"]]
        tag = {"extended_hamming": "secded", "hsiao": "hsiao"}[architecture]
        stem = {"extended_hamming": "secded", "hsiao": "hsiao_secded"}[architecture]
        source = f"{STUDY}/fresh_runs/{stem}_clk10p0ns_seed{seed}/RESULT.json"
        physical = f"{source.rsplit('/', 1)[0]}/attempt01/physical"
        report = read(f"{physical}/6_report.json")
        route_report = read(f"{physical}/5_2_route.json")
        run = read(source)
        records = {r["operation_class"]: r for r in run["operation_records"] if r["ecc_logic_e5_qualified"]}
        energy = {name: records.get(native, {}).get("power", {}).get("ecc_logic_energy_j_per_operation")
                  for name, native in mapping.items()}
        qualified = row["primary_pair_admitted"] == "True"
        if qualified and (
            any(energy[name] != float(pairs[(seed, native)][f"{tag}_energy_j"]) for name, native in mapping.items())
            or records["IDLE"]["power"]["ecc_logic_energy_j_per_operation"] != float(pairs[(seed, "IDLE")][f"{tag}_energy_j"])
        ):
            raise ValueError(f"ISCAS reviewer and canonical records differ: {source}")
        if seed not in groups:
            groups[seed] = cohort(
                f"sram22-{seed}", "sky130hd", f"SRAM22 ECC logic · seed {seed}", "green_v3_3_activity_complete_e5",
                conditions["clock_period_ns"], f'TT · {conditions["voltage_v"]} V · {conditions["temperature_c"]} °C · seed {seed}',
                boundary="sram22-ecc-logic", depthWords=256, latencyCycles=None, source="experiments/iscas/README.md",
            )
        groups[seed]["candidates"].append(case(
            architecture, source, {"runId": run["run_id"], "toolchain": run["toolchain"],
                                   "reportSha256": sha256(f"{physical}/6_report.json"),
                                   "routeReportSha256": sha256(f"{physical}/5_2_route.json")},
            routePassed=run["physical"]["finish_exit_code"] == 0,
            routeMarkers=route_report.get("detailedroute__route__drc_errors"), setupNs=float(row["setup_wns_ns"]),
            holdNs=float(row["hold_wns_ns"]), holdViolations=report["finish__timing__drv__hold_violation_count"],
            activityQualified=qualified, areaUm2=report["finish__design__instance__area__stdcell"], energyJ=energy,
            idleW={"zero": records.get("IDLE", {}).get("power", {}).get("ecc_logic_excluding_macro_w", {}).get("total_w"),
                   "pattern": None}, status="FINISHED" if qualified else row["reasons"].replace(";", ", "),
            qualifiedSource=qualified,
        ))
    return list(groups.values())


def macro_catalogue():
    pinned = read(f"{PARENT}/reports/runs/secded_clk10p0ns_seed13/run-metadata.json")["macro_sha256"]
    for width, cell in ((64, "sram22_256x64m4w8"), (8, "sram22_256x8m8w1")):
        source = f"{MACROS}/source_checkout/{cell}/{cell}"
        lef, lib = f"{source}.lef", f"{source}_tt_025C_1v80.lib"
        gds = f"{MACROS}/raw/derived_gds/{cell}.gds"
        views = {}
        for kind, file in (("lef", lef), ("liberty", lib), ("gds", gds)):
            checksum = sha256(file)
            if checksum != pinned.get(file):
                raise ValueError(f"SRAM macro view differs from the matched inventory: {file}")
            views[kind] = {"source": file, "sha256": checksum}
        metadata = macro_metadata(
            {"id": cell, "label": f"SRAM22 256 × {width}", "stack": "SKY130HD", "cell": cell,
             "depth": 256, "width": width, "ports": "1RW"}, ROOT / lef, [ROOT / lib],
        )
        yield {**metadata, "views": views, "condition": "TT · 1.80 V · 25 °C"}


def physics_profiles():
    source = f"{OPEN}/device_results.json"
    devices = read(source)
    if devices["contract_sha256"] != sha256(f"{OPEN}/device_contract.json"):
        raise ValueError("Device result contract identity differs")
    states = {"asap7_tt": ("asap7", "BSIM-CMG"), "asap7_ss_hot_low_voltage": ("asap7", "BSIM-CMG"),
              "sky130_tt": ("sky130hd", "BSIM4"), "gf180_typical": ("gf180", "BSIM4")}
    profiles = []
    for case in devices["cases"]:
        if case["id"] not in states:
            continue
        platform, model = states[case["id"]]
        profiles.append({"id": case["id"], "stack": PLATFORMS[platform], "corner": case["corner"],
                         "model": model, "voltage": case["voltage_v"], "temperature": case["temperature_c"],
                         "holdPowerW": case["hold_terminal_power_w"], "source": source, "sha256": sha256(source)})
    family_source = f"{FAMILY}/results.json"
    ihp = read(family_source)["devices"]["cases"]["ihp-sg13g2"]["cell"]
    profiles.append({"id": ihp["id"], "stack": PLATFORMS["ihp-sg13g2"], "corner": ihp["corner"], "model": "PSP103",
                     "voltage": ihp["voltage_v"], "temperature": ihp["temperature_c"], "holdPowerW": None,
                     "source": family_source, "sha256": sha256(family_source)})
    return profiles


def build():
    return {
        "version": 1, "cohorts": [*family_cohorts(), *open_cohorts(), *integrated_cohorts()],
        "macros": list(macro_catalogue()), "physicsProfiles": physics_profiles(),
        "bchSram22": [{"seed": int(r["seed"]), "setupNs": float(r["setup_wns_ns"]), "source": r["source"]}
                     for r in rows(f"{ISCAS}/bch_setup_feasibility.csv")],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the tracked projection without writing it")
    args = parser.parse_args()
    output = HERE / "evidence.json"
    projected = json.dumps(build(), ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    if args.check:
        if not output.is_file() or output.read_text(encoding="utf-8") != projected:
            raise SystemExit("PPAS evidence projection is stale. Run web/ppas/build_evidence.py.")
    else:
        output.write_text(projected, encoding="utf-8", newline="\n")
    print("PPAS evidence projection checked" if args.check else "PPAS evidence projection generated")


if __name__ == "__main__":
    main()
