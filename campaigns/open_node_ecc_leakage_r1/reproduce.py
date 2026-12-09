#!/usr/bin/env python3
"""Derive the open-node evidence table from the detached, hash-checked reports."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import zipfile

from device_leakage import CARDS, read_points
from run_campaign import CAMPAIGN, CONTRACT, FLOW
from research.phase3.common import digest, write_json


NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def raw(base, relative, expected):
    path = base.joinpath(*relative.split("/"))
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != expected:
        raise ValueError(f"Evidence hash mismatch for {path}")
    return payload


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


def value(text, line, conversion=float):
    match = re.search(rf"(?m)^\s*{line}\s+({NUMBER})(?:\s|$)", text)
    return conversion(match[1]) if match else None


def report(text, expected_time):
    if not text.strip().endswith(("NODE_EXTRACTED_DIAGNOSTICS_COMPLETE", "NODE_REPLAY_COMPLETE")):
        return None
    if not re.search(rf"(?m)^\s*time\s+1{expected_time}\s*$", text):
        raise ValueError("Report time units conflict with the platform")
    scale = 1e-3 if expected_time == "ps" else 1
    fields = {"setup_wns_ns": value(text, "worst slack max"), "hold_wns_ns": value(text, "worst slack min"),
              "setup_tns_ns": value(text, "tns max"), "hold_tns_ns": value(text, "tns min")}
    fields = {key: (number * scale if number is not None else None) for key, number in fields.items()}
    power = re.search(rf"(?m)^Total\s+({NUMBER})\s+({NUMBER})\s+({NUMBER})\s+({NUMBER})", text)
    if power is None or "Power (Watts)" not in text:
        raise ValueError("Missing power total or watt units")
    internal, switching, leakage, total = map(float, power.groups())
    if min(internal, switching, leakage) < 0 or not math.isclose(internal + switching + leakage, total, rel_tol=1e-6):
        raise ValueError("Inconsistent power report total")
    fields.update(setup_violations=value(text, "NODE_SETUP_VIOLATIONS", int),
                  hold_violations=value(text, "NODE_HOLD_VIOLATIONS", int),
                  stdcell_area_um2=value(text, "Design area"), internal_w=internal, switching_w=switching,
                  leakage_w=leakage, total_w=total, annotated_pins=value(text, "vcd", int),
                  unannotated_pins=value(text, "unannotated", int))
    return fields


def find_replay(evidence, attempt, row):
    matches = []
    for replay in (evidence / "replays").iterdir():
        path = replay / attempt / row["platform"] / row["architecture"]
        if (path / "receipt.json").is_file():
            matches.append(path)
    if len(matches) > 1:
        raise ValueError("Ambiguous duplicate replay for an extracted identity")
    return matches[0] if matches else None


def normalize_attempt(evidence, attempt, manifest, row):
    platform, architecture = row["platform"], row["architecture"]
    tech = CONTRACT["platform"][platform]
    top = CONTRACT["rtl"][architecture]["top"]
    base = attempt / "runs" / platform / architecture
    hashes = row["artifacts"]
    for path, sha in hashes.items():
        raw(base, path, sha)
    log = raw(base, "layout.log", hashes["layout.log"]).decode("utf-8", errors="replace")
    stages = f"logs/{platform}/{top}/base/"
    route_key, finish_key = stages + "5_2_route.json", stages + "6_report.json"
    route = json.loads(raw(base, route_key, hashes[route_key])) if route_key in hashes else {}
    finish = json.loads(raw(base, finish_key, hashes[finish_key])) if finish_key in hashes else {}
    markers = route.get("detailedroute__route__drc_errors")
    result = f"results/{platform}/{top}/base/"
    has_extraction = all(result + name in hashes for name in FLOW["finish_targets"])
    timing = None
    held_rows = []
    replay = find_replay(evidence, attempt.name, row)
    if replay is not None:
        receipt = json_file(replay / "receipt.json")
        parent_hashes = {result + name: hashes[result + name] for name in FLOW["finish_targets"]}
        if receipt["artifact_sha256"] != parent_hashes:
            raise ValueError("Replay does not match the extracted parent")
        reports = {name: raw(replay, name, sha).decode("utf-8", errors="replace")
                   for name, sha in receipt["report_sha256"].items()}
        if receipt["extracted_exit"] == 0:
            timing = report(reports["extracted.log"], tech["time_unit"])
        for state in receipt["states"]:
            name = f"held_{state['state']}"
            power = None
            if state["activity_exit"] == 0 and state["verification"] == "PASS" and state["window_ps"] == 2_560_000:
                raw(replay, f"{name}/held.vcd", state["waveform_sha256"])
                power = report(reports[f"{name}.log"], tech["time_unit"])
            held_rows.append({**state, "power": power})
    def timing_pass(kind):
        if timing is None:
            return None
        worst, total, count = (timing[f"{kind}_{key}"] for key in ("wns_ns", "tns_ns", "violations"))
        return None if None in (worst, total, count) else worst >= 0 and total == 0 and count == 0
    alternate = None
    name = "diagnostics_ss_fixed_rc.log"
    if name in hashes:
        alternate = report(raw(base, name, hashes[name]).decode("utf-8", errors="replace"), tech["time_unit"])
    return {
        "attempt": attempt.name, "platform": platform, "node_nm": tech["node_nm"], "architecture": architecture,
        "seed": row["seed"], "corner": tech["corner"], "voltage_v": tech["voltage_v"],
        "temperature_c": tech["temperature_c"], "clock_period_ns": FLOW["period_ns"],
        "core_margin_um": manifest.get("core_margin_um", FLOW["core_margin_um"]),
        "full_flow_exit": row["exit_code"], "extracted_artifacts_present": has_extraction,
        "route_markers": markers, "signal_route_clean": None if not has_extraction or markers is None else markers == 0,
        "setup_timing_pass": timing_pass("setup"), "hold_timing_pass": timing_pass("hold"),
        "wirelength_um": route.get("detailedroute__route__wirelength"),
        "vias": route.get("detailedroute__route__vias"),
        "stdcell_area_um2": finish.get("finish__design__instance__area__stdcell")
        if "finish__design__instance__area__stdcell" in finish else (timing or {}).get("stdcell_area_um2"),
        "vectorless_extracted": timing, "asap7_ss_with_tt_rc": alternate, "held": held_rows,
        "operation_energy_j": None, "device_gate_component_of_cell_power_w": None,
        "power_grid_solver_failed": "PSM-0021" in log,
        "errors": [line.strip() for line in log.splitlines() if "[ERROR" in line or line.startswith("ERROR:")],
    }


def normalize(archive):
    evidence = zipfile.Path(archive)
    cases = []
    for attempt in sorted((evidence / "layouts").iterdir(), key=lambda path: path.name):
        manifest = json_file(attempt / "run_manifest.json")
        if manifest["contract_sha256"] != digest(CAMPAIGN / "contract.json") or manifest["tool_image"] != FLOW["image"]:
            raise ValueError("Unrecognized layout contract or tool image")
        raw(attempt, "as_executed/run_campaign.py", manifest["runner_sha256"])
        for row in json_file(attempt / "status.json")["runs"]:
            cases.append(normalize_attempt(evidence, attempt, manifest, row))
    model_audit = json_file(evidence / "device" / "model_audit.json")
    for corner, sha in CARDS.items():
        raw(evidence / "cards", f"7nm_{corner}_160803.pm", sha)
    sweeps = json_file(evidence / "device" / "sweeps.json")
    for row in sweeps:
        case = evidence / "device" / row["corner"] / f"{row['model']}_{row['fins']}"
        for path, sha in row["artifacts"].items():
            raw(case, path, sha)
        if row["points"] is not None and read_points(case / "sweep.cir.csv", row["drain_v"]) != row["points"]:
            raise ValueError("Device points differ from the original solver output")
    rtl = {architecture: json_file(evidence / "rtl" / architecture / "receipt.json")["status"]
           for architecture in ("extended_hamming", "hsiao")}
    return {"campaign": CONTRACT["id"], "rtl_service_checks": rtl, "layout_attempts": cases,
            "asap7_model_audit": model_audit, "asap7_device_sweeps": sweeps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="Detached evidence ZIP")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="Compare against the tracked results")
    action.add_argument("--output", type=Path, help="Write the derived table to this path")
    args = parser.parse_args()
    with zipfile.ZipFile(args.evidence) as archive:
        table = normalize(archive)
    if args.check:
        if json_file(CAMPAIGN / "results.json") != table:
            parser.error("The tracked results differ from the preserved evidence")
        print(f"Verified {len(table['layout_attempts'])} layout attempts and {len(table['asap7_device_sweeps'])} device sweeps")
    else:
        write_json(args.output, table)


if __name__ == "__main__":
    main()
