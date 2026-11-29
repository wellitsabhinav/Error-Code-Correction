"""Read and normalize the pinned PPAS evidence without touching campaign files."""

import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys


REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "research/phase2_plus"))
from research.phase2_plus import evidence as qualified  # noqa: E402

DATE_PHYSICAL = "docs/date2027/revision2/results/REV2_RUN_RESULTS.csv"
DATE_ACTIVITY = "research/phase2/processed/historical_power_reanalysis.csv"
DATE_POWER = "campaigns/date_2027_breadth_remediation/analysis/B_power_components_per_seed.csv"
PHASE2 = "research/phase2_plus/processed/"
PHASE3 = "campaigns/phase3_joint_optimization_r1/results/"
PHASE4_CONTRACT = "campaigns/phase4_codeword_isolation_r1/contract.json"
SCOPES = {
    "date": ("pair", "standalone SECDED codec pair"),
    "phase2_plus": ("pair", "standalone SECDED codec pair"),
    "phase3_retiming": ("pair", "standalone SECDED pair with registered raw echo"),
    "phase3_exclusive": ("codec_operation", "exclusive SECDED read or write with raw echo"),
    "iscas_sram22": ("sram_access", "SRAM22 ECC and wrapper logic, macro energy excluded"),
    "phase3_sram22": ("sram_access", "Phase III SRAM22 ECC and wrapper logic, macro energy excluded"),
}


class Sources:
    def __init__(self, commit):
        self.commit = commit
        self.hashes = {}
        self._blobs = {}

    def blob(self, path, expected=None):
        if path not in self._blobs:
            raw = subprocess.check_output(["git", "cat-file", "--filters", f"{self.commit}:{path}"], cwd=REPO,
                                          env=dict(os.environ, GIT_NO_LAZY_FETCH="1"), timeout=45)
            self._blobs[path] = raw
            self.hashes[path] = hashlib.sha256(raw).hexdigest()
        if expected and self.hashes[path] != expected:
            raise ValueError(f"Pinned evidence hash mismatch for {path}")
        return self._blobs[path]

    def json(self, path, expected=None):
        return json.loads(self.blob(path, expected))

    def csv(self, path, expected=None):
        return list(csv.DictReader(io.StringIO(self.blob(path, expected).decode("utf-8-sig"), newline="")))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def numeric(row, mapping, cast=float):
    return {dest: cast(row[src]) if row.get(src) not in (None, "") else None for dest, src in mapping.items()}


def active_metrics(energy_j, duration_s, count, power):
    require(count > 0 and duration_s > 0 and energy_j >= 0, "Invalid useful operation denominator or energy")
    require(math.isclose(energy_j * count, power["total_w"] * duration_s, rel_tol=1e-12, abs_tol=1e-20),
            "Published energy differs from power, window and count")
    return {"active_energy_j_per_useful_operation": energy_j, "window_s": duration_s,
            "completed_useful_operations": count, "useful_throughput_per_s": count / duration_s,
            **{f"active_{key}": power[key] for key in ("total_w", "internal_w", "switching_w", "leakage_w")}}


def observation(family, seed, workload, identity, architecture, metrics, **metadata):
    unit, scope = SCOPES[family]
    return {"cohort": f"{family}/seed{seed}/{workload}", "family": family, "seed": seed, "workload": workload,
            "physical_identity": identity, "architecture": architecture, "functional_unit": unit,
            "power_boundary": scope, "technology": "SKY130HD", "pvt": "TT 1.8 V 25 C",
            "payload_bits": 64, "codeword_bits": 72,
            "storage_words": 256 if unit == "sram_access" else None, **metrics, **metadata}


def date_observations(source, contract):
    admitted = qualified.historical_date(source)
    phys = {row["run_id"]: row for row in source.csv(DATE_PHYSICAL)}
    power = {row["run_id"]: row for row in source.csv(DATE_POWER)}
    traces = {(int(row["seed"]), row["architecture"]): row for row in source.csv(DATE_ACTIVITY)}
    for pair in admitted:
        require(tuple(candidate.name for candidate in pair) == tuple(contract["date_designs"]), "DATE designs changed")
        for item in pair:
            run = item.identity.split("/")[-1]
            row, measured = phys[run], power[run]
            trace = traces[item.seed, item.name]
            require(item.seed in contract["date_seeds"] and measured["evidence_join_status"] == "PASS",
                    f"DATE evidence join failed for {run}")
            metrics = numeric(row, {"setup_wns_ns": "signed_worst_setup_slack_ns", "setup_tns_ns": "tns_ns",
                                    "hold_wns_ns": "worst_hold_slack_ns", "stdcell_area_um2": "standard_cell_instance_area_um2"})
            metrics.update(numeric(row, {"latency_cycles": "latency_cycles", "initiation_interval": "initiation_interval_cycles",
                                         "setup_violations": "setup_violation_count", "hold_violations": "hold_violation_count",
                                         "route_markers": "final_drc_count", "sequential_cells": "sequential_cell_count"}, int))
            watts = numeric(measured, {f"{key}_w": f"{key}_power_w" for key in ("total", "internal", "switching", "leakage")})
            metrics.update(active_metrics(item.energy_j["CONCURRENT_NO_ERROR"], float(trace["interval_ps"]) * 1e-12,
                                          int(trace["completed_operations"]), watts))
            yield observation("date", item.seed, "concurrent_no_error", item.identity, item.name, metrics,
                              route_complete=item.service.route_complete and row["physical_exit_status"] == "0",
                              clock_period_ns=10.0, logical_workload=qualified.DATE_WORKLOAD,
                              service_contract=qualified.DATE_SERVICE, code_identity="extended-Hamming (72,64)",
                              physical_evidence="HISTORICAL_ROUTED_TOOL_ESTIMATE", activity_evidence=trace["classification"],
                              power_method="A_historical_reference", physical_source=f"{DATE_PHYSICAL}#{run}",
                              activity_source=f"{DATE_POWER}#{run}", activity_sha256=measured["vcd_sha256"],
                              sdc_sha256=measured["final_sdc_sha256"], netlist_sha256=measured["final_netlist_sha256"],
                              spef_sha256=measured["final_spef_sha256"], flow_identity=measured["effective_environment_sha256"])


def phase2_observations(source, contract):
    physical_file = f"{PHASE2}physical_characterization.csv"
    activity_file = f"{PHASE2}estimator_comparison.csv"
    inventory = {(row["physical_identity"], row["artifact"]): row["sha256"]
                 for row in source.csv(f"{PHASE2}physical_artifact_inventory.csv") if row["status"] == "RECONSTRUCTED"}
    measurements = {row["physical_identity"]: row for row in source.csv(activity_file)
                    if row["method"] == "B" and row["workload_identity"] == contract["phase2_plus_activity"]}
    for row in source.csv(physical_file):
        identity = row["physical_identity"]
        active = measurements[identity]
        require(all(row[key] == active[key] for key in ("architecture_id", "placement_seed", "service_contract",
                                                       "technology", "source_model_identity"))
                and row["eligibility"] == active["eligibility"] == "ADMITTED"
                and float(active["direct_vcd_pin_fraction"]) >= 0.95 and float(active["unknown_bit_time_ps"]) == 0,
                f"Unqualified Phase II+ identity {identity}")
        metrics = numeric(row, {key: key for key in ("setup_wns_ns", "hold_wns_ns", "stdcell_area_um2",
                                                     "die_area_um2", "core_area_um2")})
        metrics.update(numeric(row, {"latency_cycles": "latency_cycles", "initiation_interval": "initiation_interval_cycles",
                                     "setup_violations": "setup_violations", "hold_violations": "hold_violations",
                                     "route_markers": "detail_route_drc_markers"}, int))
        watts = numeric(active, {key: key for key in ("total_w", "internal_w", "switching_w", "leakage_w")})
        metrics.update(active_metrics(float(active["energy_pj"]) * 1e-12, float(active["window_ps"]) * 1e-12,
                                      int(active["scoreboard_completed"]), watts))
        yield observation("phase2_plus", int(row["placement_seed"]), active["workload_identity"], identity,
                          row["architecture_id"], metrics, route_complete=row["route_complete"] == "True",
                          clock_period_ns=10.0, logical_workload=active["workload_identity"],
                          service_contract=row["service_contract"], code_identity="extended-Hamming (72,64)",
                          physical_evidence=row["evidence_class"], activity_evidence="QUALIFIED_ZERO_DELAY_SIMULATION",
                          power_method="B", physical_source=f"{physical_file}#{identity}",
                          activity_source=f"{activity_file}#{identity}:B", activity_sha256=active["waveform_sha256"],
                          sdc_sha256=inventory[identity, "6_final.sdc"], netlist_sha256=inventory[identity, "6_final.v"],
                          spef_sha256=inventory[identity, "6_final.spef"], flow_identity=row["source_model_identity"])


def iscas_observations(source, contract):
    pairs, _, _ = qualified.admitted_iscas(source)
    paired_seeds = {pair[0].seed for pair in pairs}
    read, manifest = qualified.sealed_iscas(source)
    inputs = {row["record_id"]: row for row in manifest["new_activity_power_records"]}
    for run in manifest["canonical_fresh_runs"]:
        seed, architecture = run["physical_seed"], run["architecture_id"]
        require(seed in contract["iscas_seeds"], "Unexpected ISCAS seed")
        result = read(run["canonical_result"], run["canonical_result_sha256"])
        physical = read(run["physical_result"], run["physical_result_sha256"])["physical"]
        artifacts = physical["artifacts"]
        root = run["physical_result"].rsplit("/", 1)[0]
        report_path = f"{root}/attempt01/physical/6_report.json"
        report = read(report_path)
        route_path = f"{root}/attempt01/physical/5_2_route.json"
        detail_route = read(route_path)
        metrics = numeric(report, {"setup_wns_ns": "finish__timing__setup__ws", "setup_tns_ns": "finish__timing__setup__tns",
                                   "hold_wns_ns": "finish__timing__hold__ws", "hold_tns_ns": "finish__timing__hold__tns",
                                   "stdcell_area_um2": "finish__design__instance__area__stdcell",
                                   "core_area_um2": "finish__design__core__area", "die_area_um2": "finish__design__die__area",
                                   "macro_area_um2": "finish__design__instance__area__macros"})
        metrics.update(numeric(report, {"setup_violations": "finish__timing__drv__setup_violation_count",
                                        "hold_violations": "finish__timing__drv__hold_violation_count",
                                        "sequential_cells": "finish__design__instance__count__class:sequential_cell"}, int))
        metrics.update(latency_cycles=1, initiation_interval=1, route_markers=detail_route["detailedroute__route__drc_errors"])
        entries = {entry["operation_class"]: entry for entry in result["operation_records"]
                   if entry["qualification"] == qualified.QUALIFIED}
        idle = entries.get("IDLE")
        if idle:
            metrics.update(clocked_idle_w=idle["power"]["ecc_logic_excluding_macro_w"]["total_w"],
                           idle_window_s=idle["measurement_duration_seconds"])
        for operation in qualified.OPERATIONS[1:]:
            if operation not in entries:
                continue
            entry = entries[operation]
            active = inputs[entry["record_id"]]
            netlist = active["routed_netlist_sha256"]
            if idle:
                require(idle["routed_netlist_sha256"] == netlist
                        and inputs[idle["record_id"]]["spef_sha256"] == active["spef_sha256"],
                        "ISCAS idle and active artifacts differ")
            watts = entry["power"]["ecc_logic_excluding_macro_w"]
            require(active["source_result_sha256"] == run["canonical_result_sha256"]
                    and active["activity_sha256"] == entry["activity"]["sha256"]
                    and netlist == entry["routed_netlist_sha256"] == artifacts["6_final.v"]["sha256"]
                    and active["spef_sha256"] == artifacts["6_final.spef"]["sha256"],
                    "ISCAS active source hash differs")
            active_values = active_metrics(active["energy_j_per_operation"], active["measurement_duration_seconds"],
                                           active["exact_operation_count"], watts)
            base = f"{qualified.ISCAS}/{run['canonical_result']}"
            yield observation("iscas_sram22", seed, operation, f"ISCAS-v3.3/{root.split('/')[-1]}", architecture,
                              metrics | active_values, route_complete=physical["finish_exit_code"] == 0,
                              clock_period_ns=run["clock_period_ns"], logical_workload=active["workload_sha256"],
                              service_contract=qualified.SRAM_SERVICE, code_identity=architecture,
                              physical_evidence="FROZEN_E5_ROUTED_TOOL_RESULT", activity_evidence=active["qualification"],
                              power_method="E5_ZERO_DELAY", physical_source=f"{qualified.ISCAS}/{report_path}",
                              route_markers_source=f"{qualified.ISCAS}/{route_path}",
                              activity_source=f"{base}#{entry['record_id']}", activity_sha256=active["activity_sha256"],
                              idle_source=f"{base}#{idle['record_id']}" if idle else None, netlist_sha256=netlist,
                              sdc_sha256=artifacts["6_final.sdc"]["sha256"],
                              spef_sha256=active["spef_sha256"], flow_identity="ISCAS v3.3 E5 inherited SRAM22 views",
                              excluded_reason=None if seed in paired_seeds else "INCOMPLETE_FIVE_OPERATION_PAIR")


def phase3_admitted_activity(active, physical, hashed):
    require(active["eligibility"] == "ADMITTED" and active["method"] == "B"
            and physical["eligibility"] == "ADMITTED" and physical["pvt"] == "TT 1.8 V 25 C"
            and active["primary_activity_match"] == active["direct_pins_unchanged"] == "True"
            and float(active["unknown_bit_time_ps"]) == 0 and float(active["direct_pin_fraction"]) >= 0.95,
            f"Unqualified Phase III activity {active['artifact_reference']}")
    candidate = json.loads(active["route_sha256"])
    require(all(candidate[f"6_final.{ext}"] == hashed[f"6_final.{ext}"] for ext in ("odb", "v", "spef", "sdc"))
            and all(active[key] == physical[key] for key in ("candidate_id", "physical_identity", "code_id", "seed"))
            and float(active["clock_period_ns"]) == float(physical["clock_period_ns"]),
            "Phase III route and activity differ")


def phase3_observations(source, contract):
    physical_file, activity_file = f"{PHASE3}physical_results.csv", f"{PHASE3}energy_results.csv"
    indexed = {}
    for row in source.csv(activity_file):
        if row["method"] == "B" and row["eligibility"] == "ADMITTED":
            indexed.setdefault(row["physical_identity"], {})[row["workload"]] = row
    controls = {identity: name for name, identity in source.json(PHASE4_CONTRACT)["physical"]["controls"].items()}
    control_id, retimed_id = contract["phase3_retiming_designs"]
    for row in source.csv(physical_file):
        identity, arch, seed = row["physical_identity"], row["candidate_id"], int(row["seed"])
        if arch in (control_id, retimed_id) and seed in contract["phase3_retiming_seeds"] and identity == f"route-{arch}-seed{seed}-10ns":
            family, label = "phase3_retiming", "retimed" if arch == retimed_id else "same_code_control"
        elif arch in controls and row["operation_boundary"] == "EXCLUSIVE_CODEC" and row["mode"] == "route":
            family, label = "phase3_exclusive", controls[arch]
        elif row["operation_boundary"] == "SRAM22_256x72" and row["mode"] == "route":
            family, label = "phase3_sram22", arch
        else:
            continue
        metrics = numeric(row, {key: key for key in ("setup_wns_ns", "hold_wns_ns", "setup_tns_ns", "hold_tns_ns",
                                                     "die_area_um2", "core_area_um2", "macro_area_um2")})
        metrics.update(numeric(row, {"latency_cycles": "latency_cycles", "initiation_interval": "initiation_interval",
                                     "setup_violations": "setup_violations", "hold_violations": "hold_violations",
                                     "route_markers": "detail_route_drc_markers", "sequential_cells": "routed_sequential_count"}, int))
        metrics.update(stdcell_area_um2=float(row["area_um2"]), die_outline_um=row["die_outline_um"] or None)
        hashed = {path.rsplit("/", 1)[-1]: digest for path, digest in json.loads(row["routed_artifact_sha256"]).items()}
        active_rows = indexed.get(identity, {})
        idle = active_rows.get("idle")
        if idle:
            phase3_admitted_activity(idle, row, hashed)
            metrics.update(clocked_idle_w=float(idle["idle_w"]), idle_window_s=float(idle["window_ps"]) * 1e-12)
        provenance = {"clock_period_ns": float(row["clock_period_ns"]), "route_complete": row["route_complete"] == "True",
                      "service_contract": row["operation_boundary"] + ":SECDED_72_64_W1_CORRECT_W2_DETECT",
                      "code_identity": row["code_id"], "candidate_id": arch, "physical_evidence": row["evidence_class"],
                      "physical_source": f"{physical_file}#{identity}", "physical_receipt_sha256": row["artifact_sha256"],
                      "sdc_sha256": hashed.get("6_final.sdc"), "netlist_sha256": hashed.get("6_final.v"),
                      "spef_sha256": hashed.get("6_final.spef"), "flow_identity": row["image"],
                      "idle_source": f"{activity_file}#{identity}:idle:B" if idle else None}
        if not active_rows:
            yield observation(family, seed, "no_qualified_activity", identity, label, metrics, **provenance,
                              excluded_reason="PHASE3_PHYSICAL_OR_ACTIVITY_GATE")
            continue
        for workload, active in sorted(active_rows.items()):
            if workload == "idle":
                continue
            phase3_admitted_activity(active, row, hashed)
            count = (int(active["completed_pairs"]) if family == "phase3_retiming"
                     else int(active["completed_reads"]) + int(active["completed_writes"]))
            watts = numeric(active, {key: key for key in ("total_w", "internal_w", "switching_w", "leakage_w")})
            values = active_metrics(float(active["energy_pj"]) * 1e-12, float(active["window_ps"]) * 1e-12, count, watts)
            yield observation(family, seed, workload, identity, label, metrics | values, **provenance,
                              logical_workload=active["workload_sha256"], activity_evidence=active["evidence_class"],
                              power_method="B", activity_source=f"{activity_file}#{identity}:{workload}:B",
                              activity_receipt_sha256=active["artifact_sha256"])


def observations(source, contract):
    for adapter in (date_observations, phase2_observations, iscas_observations, phase3_observations):
        yield from adapter(source, contract["evidence"])
