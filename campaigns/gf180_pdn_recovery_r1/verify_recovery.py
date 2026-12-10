#!/usr/bin/env python3
"""Derive and verify the GF180 power-grid recovery from its detached evidence."""

import argparse
import csv
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import zipfile

from run_recovery import (
    BENCH, CAMPAIGN, CONTRACT, CONTROLS, FLOW, MODES, OPERATIONS, digest, extract_case, input_identity,
    read_json, result_path, validate_simulation, verified_bytes, workload_vectors, write_json,
)
from measure_workload import EXECUTION
from analyze_study import POWER, UNAVAILABLE, analyze, timing_pass
from reproduce import NUMBER, report
from reproduce_study import PARENT_ARCHIVE, unseal


RAILS = ("VDD", "VSS")
CUTS = FLOW["res_ohm_per_cut"]
GRID_REPORT = re.compile(rf"(?ms)^Net\s+:\s+(VDD|VSS)\s*$"
                         rf".*?^Total power\s+:\s+({NUMBER}) W\s*$"
                         rf".*?^Worstcase IR drop:\s+({NUMBER}) V\s*$")
SINGLE_CUT = re.compile(r"(?ms)^[ \t]*VIA[ \t]+(\S+)[^\n]*\n(.*?)^[ \t]*END[ \t]+\1[ \t]*$")


def read_log(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def via_source(case):
    lef = case / "stack.tech.lef"
    stock_rc = case / "stock_setRC.tcl"
    for path, suffix in ((lef, "_tech.lef"), (stock_rc, "/setRC.tcl")):
        expected, = (sha for name, sha in CONTRACT["tool_files_sha256"].items() if name.endswith(suffix))
        if digest(path) != expected:
            raise ValueError(f"Pinned via source differs at {path}")
    values = {layer: {} for layer in CUTS}
    for name, definition in SINGLE_CUT.findall(lef.read_text(encoding="ascii")):
        matches = list(re.finditer(r"(?m)^\s*LAYER\s+(\w+)\s*;", definition))
        resistance = re.search(rf"(?m)^\s*RESISTANCE\s+({NUMBER})\s*;", definition)
        for before, after in zip(matches, matches[1:]):
            cut = before[1]
            shapes = definition[before.end():after.start()]
            if cut in values and resistance and len(re.findall(r"(?m)^\s*RECT\s", shapes)) == 1:
                values[cut][name] = float(resistance[1])
    for layer, recorded in values.items():
        if not recorded or set(recorded.values()) != {CUTS[layer]}:
            raise ValueError(f"The named single cuts disagree with the {layer} override")
    return values


def grid_report(text):
    records = {}
    for rail, watts, drop in GRID_REPORT.findall(text):
        if rail in records or any(not math.isfinite(v) or v < 0 for v in (float(watts), float(drop))):
            raise ValueError(f"Invalid PDNSim report on {rail}")
        records[rail] = {"reported_power": watts, "worst_drop_v": float(drop)}
    if set(records) != set(RAILS) or any(f"All shapes on net {rail} are connected." not in text for rail in RAILS):
        return None
    return records


def voltages(path, rail):
    extrema = {}
    field = ("Instance", "Terminal", "Layer", "X location", "Y location", "Voltage")
    reduce = min if rail == "VDD" else max
    with path.open(encoding="ascii", newline="") as stream:
        rows = csv.DictReader(stream)
        if tuple(rows.fieldnames or ()) != field:
            raise ValueError(f"Unexpected voltage report columns at {path}")
        for row in rows:
            value = float(row["Voltage"])
            instance = row["Instance"]
            if not instance or row["Terminal"] != rail or not math.isfinite(value):
                raise ValueError(f"Invalid {rail} terminal voltage at {path}")
            extrema[instance] = reduce(value, extrema.get(instance, value))
    return extrema


def recover_instance_supply(window, records, exact_watts):
    for rail in RAILS:
        expected = Decimal(records[rail]["reported_power"])
        step = Decimal(1).scaleb(expected.as_tuple().exponent)
        if abs(Decimal(str(exact_watts)) - expected) > step / 2 + Decimal("1e-12"):
            raise ValueError(f"PDNSim {rail} power and workload activity differ in {window}")
    vdd, vss = [voltages(window / f"{rail}-voltage.csv", rail) for rail in RAILS]
    if not vdd or vdd.keys() != vss.keys():
        raise ValueError(f"Unpaired local rail measurements at {window}")
    low_instance = min(vdd, key=lambda instance: (vdd[instance] - vss[instance], instance))
    local_supply = vdd[low_instance] - vss[low_instance]
    if not 0 < local_supply <= FLOW["voltage_v"] + 1e-6:
        raise ValueError(f"Invalid delivered supply at {window}")
    return {"rails": records, "matched_instances": len(vdd), "minimum_supply_instance": low_instance,
            "minimum_instance_supply_v": local_supply, "maximum_instance_supply_loss_v": FLOW["voltage_v"] - local_supply}


def window_record(case, status, op, routed):
    window = case / "workloads" / op
    vectors = "".join(workload_vectors(case.name, op)).encode("ascii")
    if (window / "vectors.txt").read_bytes() != vectors:
        raise ValueError(f"Workload vectors differ at {window}")
    simulation = validate_simulation(window, op, status["simulation_exit"][op])
    if (simulation is not None) != (op in status["verified_workloads"]):
        raise ValueError(f"Gate simulation receipt differs from evidence at {window}")
    marker = window / "activity.exit"
    exit_code = int(marker.read_text(encoding="ascii")) if marker.is_file() else None
    text = read_log(window / "activity.log")
    power = report(text, "ns") if exit_code == 0 else None
    setup, hold = (timing_pass(power, kind) for kind in ("setup", "hold"))
    coverage = supply = None
    if power:
        pin_count = power["annotated_pins"] + power["unannotated_pins"]
        coverage = power["annotated_pins"] / pin_count if pin_count else None
        ranges = grid_report(text)
        if ranges is not None and all(f"GF180_RAIL_COMPLETE {rail}" in text for rail in RAILS):
            supply = recover_instance_supply(window, ranges, power["total_w"])
    threshold = EXECUTION["minimum_vcd_pin_coverage"]
    qualified = (routed and setup is True and hold is True and simulation is not None and
                 coverage is not None and coverage >= threshold and supply is not None)
    e_j = None
    if qualified and simulation["completed"]:
        dt = simulation["window_ns"] * 1e-9 / simulation["completed"]
        e_j = {component: power[f"{component}_w"] * dt for component in POWER}
    return {"simulation": simulation, "replay_exit": exit_code, "pin_coverage": coverage, "power": power,
            "static_grid": supply, "setup_pass": setup, "hold_pass": hold,
            "qualified": qualified, "operation_energy_j": e_j}


def spef_body(path):
    return b"".join(line for line in path.read_bytes().splitlines(keepends=True) if not line.startswith(b"*DATE "))


def same_stage_inputs(case, original, row, arch, top):
    attempt = f"layouts/{row['attempt']}"
    run = json.loads(original.read(f"{attempt}/status.json"))
    entry, = (item for item in run["runs"] if item["platform"] == FLOW["platform"] and item["architecture"] == arch)
    source = f"{attempt}/runs/{FLOW['platform']}/{arch}"
    route = f"logs/{FLOW['platform']}/{top}/base/5_2_route.json"
    for name, archive_key in (("layout.log", "layout.log"), ("config.mk", "config.mk"), ("5_2_route.json", route)):
        if (case / "parent" / name).read_bytes() != verified_bytes(
            original, f"{source}/{archive_key}", entry["artifacts"][archive_key]
        ):
            raise ValueError(f"Parent {name} differs for {arch}")
    for mode in MODES:
        checks = {case / mode / "config.mk": entry["artifacts"]["config.mk"]}
        checks.update({result_path(case, mode, top) / name: sha
                       for name, sha in CONTRACT["checkpoints"][arch].items()})
        if any(digest(path) != sha for path, sha in checks.items()):
            raise ValueError(f"Finish inputs differ for {mode}/{arch}")


def normalize_case(case, identity):
    status = read_json(case / "status.json")
    top = identity["top"]
    stock = result_path(case, "stock", top)
    repaired = result_path(case, "repaired", top)
    control_text, finish_text = (read_log(case / f"{mode}.log") for mode in MODES)
    pins = CONTRACT["tool_files_sha256"]
    checksums = "".join(f"{sha}  {name}\n" for name, sha in pins.items())
    if (case / "tool-inputs.sha256").read_text(encoding="ascii") != checksums:
        raise ValueError(f"Tool input manifest differs at {case}")
    # The finish wrapper checks these files before Make. On Windows the merged
    # stderr header can overlap its stdout prologue. Use the full replay receipt.
    replay_text = read_log(case / "replay.log")
    if status["measurements"] is not None and any(f"{name}: OK" not in replay_text for name in pins):
        raise ValueError(f"The activity replay has unverified tool inputs at {case}")
    control = (status["finish_exit"]["stock"] not in (None, 0) and "[ERROR PSM-0021]" in control_text
               and all(f"{layer} has zero resistance." in control_text for layer in CUTS))
    finished = status["finish_exit"]["repaired"] == 0 and "GF180_FINISH_COMPLETE repaired" in finish_text
    explicit_rc = {name: float(after) for name, after in re.findall(
        rf"(?m)^GF180_CUT_RESISTANCE_OHM (Via\d+) {NUMBER} ({NUMBER})$", finish_text)}
    routes = read_json(case / "parent" / "5_2_route.json")
    route_markers = routes["detailedroute__route__drc_errors"]
    products = ("6_final.def", "6_final.v", "6_final.sdc")
    same_outputs = {}
    if finished:
        same_outputs = {name: digest(stock / name) == digest(repaired / name) for name in products}
        same_outputs["spef_except_timestamp"] = spef_body(stock / "6_final.spef") == spef_body(repaired / "6_final.spef")
        same_outputs["parent_mapped_netlist"] = digest(repaired / "6_final.v") == identity["inputs_sha256"]["6_final.v"]
        same_outputs["parent_sdc"] = digest(repaired / "6_final.sdc") == identity["inputs_sha256"]["6_final.sdc"]
        same_outputs["parent_spef_except_timestamp"] = spef_body(repaired / "6_final.spef") == spef_body(case / "parent" / "6_final.spef")
    finish_grid = grid_report(finish_text) if finished else None
    routed = (control and finished and explicit_rc == CUTS and bool(finish_grid) and all(same_outputs.values())
              and route_markers == 0)
    measured = status["measurements"]
    windows = {op: window_record(case, measured, op, routed) for op in OPERATIONS} if measured else {}
    qualified = bool(windows) and measured["replay_exit"] == 0 and all(window["qualified"] for window in windows.values())
    area = None
    if finished:
        finish = case / "repaired" / "logs" / FLOW["platform"] / top / "base" / "6_report.json"
        area = read_json(finish)["finish__design__instance__area__stdcell"]
    files = (*products, "6_final.odb", "6_final.spef")
    return {"architecture": case.name, "platform": FLOW["platform"], "replay_corner": "gf180_nominal_pdn_recovery",
            "finish_exit": status["finish_exit"], "stock_psm_0021_reproduced": control, "finish_completed": finished,
            "shared_geometry_and_signal_inputs": same_outputs, "route_markers": route_markers,
            "finish_static_grid": finish_grid, "cut_resistance_ohm": explicit_rc or None,
            "stdcell_area_um2": area, "checkpoint_sha256": CONTRACT["checkpoints"][case.name],
            "repaired_sha256": {name: digest(repaired / name) for name in files if (repaired / name).is_file()},
            "window_cohort_qualified": qualified, "decision_eligible": qualified, "windows": windows, **UNAVAILABLE}


def derive(parent_archive, raw):
    cohort = input_identity(parent_archive)
    receipt = read_json(raw / "run.json")
    sources = {name: CAMPAIGN / name for name in CONTROLS} | {BENCH.name: BENCH}
    if receipt["campaign"] != CONTRACT["id"] or set(receipt["source_sha256"]) != set(sources):
        raise ValueError("Unexpected recovery receipt")
    for name, current in sources.items():
        sha = receipt["source_sha256"][name]
        if digest(current) != sha or digest(raw / "as_executed" / name) != sha:
            raise ValueError(f"Recovery control SHA-256 differs for {name}")
    cases = []
    via_values = None
    with zipfile.ZipFile(parent_archive) as archive, TemporaryDirectory() as scratch:
        for arch, row in cohort.items():
            case = raw / arch
            identity = extract_case(archive, row, Path(scratch))
            if identity != read_json(case / "identity.json") or any(
                digest(case / "parent" / name) != sha for name, sha in identity["inputs_sha256"].items()
            ):
                raise ValueError(f"Parent routing archive differs for {arch}")
            same_stage_inputs(case, archive, row, arch, identity["top"])
            values = via_source(case)
            if via_values is not None and via_values != values:
                raise ValueError("The paired cases use different via inputs")
            via_values = values
            cases.append(normalize_case(case, identity))
    return {"campaign": CONTRACT["id"], "contract_sha256": digest(CAMPAIGN / "contract.json"),
            "via_values_from_lef_ohm": via_values, "cases": cases}


def pack(parent, raw, incidents, destination):
    sources = {PARENT_ARCHIVE: parent}
    for prefix, path in (("raw", raw), ("audit", incidents)):
        sources.update({f"{prefix}/{source.relative_to(path).as_posix()}": source
                        for source in path.rglob("*") if source.is_file()})
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        manifest = {}
        for name, path in sorted(sources.items()):
            data = path.read_bytes()
            manifest[name] = hashlib.sha256(data).hexdigest()
            archive.writestr(name, data)
        archive.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    for mode, names in (("derive", ("parent", "raw", "output")), ("pack", ("parent", "raw", "incidents", "output")),
                        ("check", ("archive",))):
        command = commands.add_parser(mode)
        for name in names:
            command.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.mode == "pack":
        pack(args.parent, args.raw, args.incidents, args.output)
        print(digest(args.output), args.output.name)
        return
    if args.mode == "derive":
        result = derive(args.parent, args.raw)
        write_json(args.output / "results.json", result)
        write_json(args.output / "deployment_results.json", {**analyze(result), "campaign": CONTRACT["id"]})
        return
    if digest(args.archive) != (CAMPAIGN / "evidence.sha256").read_text(encoding="ascii").split()[0]:
        parser.error("The detached evidence archive SHA-256 differs")
    with TemporaryDirectory(prefix="greens-gf180-") as directory:
        archive = Path(directory)
        entries = unseal(args.archive, archive)
        result = derive(archive / PARENT_ARCHIVE, archive / "raw")
    if result != read_json(CAMPAIGN / "results.json") or {**analyze(result), "campaign": CONTRACT["id"]} != read_json(
        CAMPAIGN / "deployment_results.json"
    ):
        parser.error("The tracked results differ from the sealed evidence")
    if not all(case["decision_eligible"] for case in result["cases"]):
        parser.error("The paired GF180 power-grid cohort did not qualify")
    print(f"Verified {entries} evidence entries and {len(OPERATIONS) * len(result['cases'])} GF180 workload windows")


if __name__ == "__main__":
    main()
