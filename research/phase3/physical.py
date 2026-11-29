"""Pinned ORFS synthesis, route admission and Phase II+ replication."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import time

from common import (BUDGET, CONTRACT, DEFAULT_RAW, PACKAGE, PHYSICAL, container,
                    digest, read_json, remaining, run_logged, state, storage,
                    storage_ok, worker_lock, write_json, wsl)

EDA = PACKAGE / "eda"
PARENT_TOPS = {
    "secded_comb": "gate04_secded_comb_72_64",
    "secded_pipe": "gate04_secded_pipe_72_64",
}
RAW_FILES = (*PHYSICAL["required_route_artifacts"], "6_final.def", "1_2_yosys.v",
             "1_synth.sdc", "3_3_place_gp.odb", "5_2_route.odb")
SLACK = re.compile(r"^worst slack (max|min)\s+([-+\d.eE]+)\s*$", re.MULTILINE)
CELL = re.compile(r"^\s*(sky130_fd_sc_hd__\w+)\s+(?:\\\S+\s*|\S+)\s*\(", re.MULTILINE)


def display_path(path, root):
    return path.relative_to(root).as_posix()


def results_directory(directory, top, seed):
    return directory / f"results/sky130hd/{top}/seed{seed}"


def load_optional(path):
    return read_json(path) if path.is_file() else {}


def spef_capacitance(path):
    if not path.is_file():
        return None
    units = {"PF": 1.0, "FF": 0.001, "NF": 1000.0}
    unit, capacitance = None, 0.0
    with path.open(encoding="ascii") as stream:
        for line in stream:
            if line.startswith("*C_UNIT "):
                _, scale, name = line.split()
                unit = float(scale) * units[name.upper()]
            elif line.startswith("*D_NET "):
                capacitance += float(line.split()[2])
    return capacitance * unit if unit is not None else None


def die_box(path):
    if path.is_file():
        with path.open(encoding="ascii") as stream:
            for line in stream:
                if line.startswith("UNITS DISTANCE MICRONS "):
                    units = int(line.split()[3])
                if line.startswith("DIEAREA "):
                    return [int(value) / units for value in re.findall(r"-?\d+", line)]
    return None


def physical_metrics(directory, spec, exit_code, reason):
    top, seed = spec["top"], spec["seed"]
    result = results_directory(directory, top, seed)
    logs = directory / f"logs/sky130hd/{top}/seed{seed}"
    reports = directory / f"reports/sky130hd/{top}/seed{seed}"
    final = load_optional(logs / "6_report.json")
    drt = load_optional(logs / "5_2_route.json")
    synth = load_optional(logs / "1_synth.json")
    placement = directory / "global-placement.txt"
    synth_netlist = result / "1_2_yosys.v"
    cell_counts = Counter(CELL.findall(synth_netlist.read_text(encoding="ascii"))) if synth_netlist.exists() else {}
    required = [result / file for file in PHYSICAL["required_route_artifacts"]]
    route_complete = (all(path.is_file() for path in required)
                      and drt.get("detailedroute__flow__errors__count") == 0)
    finish_fields = {
        "setup_wns_ns": "timing__setup__ws", "hold_wns_ns": "timing__hold__ws",
        "setup_tns_ns": "timing__setup__tns", "hold_tns_ns": "timing__hold__tns",
        "setup_violations": "timing__drv__setup_violation_count",
        "hold_violations": "timing__drv__hold_violation_count",
        "area_um2": "design__instance__area__stdcell", "die_area_um2": "design__die__area",
        "core_area_um2": "design__core__area",
        "routed_stdcell_count": "design__instance__count__stdcell",
        "clock_buffer_count": "design__instance__count__class:clock_buffer",
        "clock_inverter_count": "design__instance__count__class:clock_inverter",
        "clock_buffer_area_um2": "design__instance__area__class:clock_buffer",
        "clock_inverter_area_um2": "design__instance__area__class:clock_inverter",
        "routed_sequential_count": "design__instance__count__class:sequential_cell",
    }
    data = {key: final.get(f"finish__{metric}") for key, metric in finish_fields.items()}
    drc = drt.get("detailedroute__route__drc_errors")
    available = [data[key] for key in ("setup_wns_ns", "hold_wns_ns")]
    timing_pass = (all(value is not None and value >= 0 for value in available)
                   and all(data[key] == 0 for key in ("setup_tns_ns", "hold_tns_ns",
                                                      "setup_violations", "hold_violations")))
    artifacts = {}
    for path in [*(result / name for name in RAW_FILES), *sorted(logs.glob("*.json")),
                 *(reports / file for file in ("synth_stat.txt", "6_finish.rpt", "5_route_drc.rpt")),
                 placement, *(directory / file for file in ("flow.log", "flow.command.json", "inputs.json"))]:
        if path.is_file():
            artifacts[display_path(path, directory)] = digest(path)
    log_text = (directory / "flow.log").read_text(encoding="utf-8", errors="replace")
    if spec["mode"] == "route":
        eligibility = ("ADMITTED" if route_complete and timing_pass and drc == 0 and exit_code == 0
                       else "INFEASIBLE" if route_complete and None not in available and drc is not None
                       else "FAILED_OR_PARTIAL")
    else:
        eligibility = "SCREENING_ONLY" if synth and exit_code == 0 else "FAILED_OR_PARTIAL"
    return data | {
        "eligibility": eligibility, "route_complete": route_complete, "setup_pass": (
            data["setup_wns_ns"] >= 0 and data["setup_tns_ns"] == 0 and data["setup_violations"] == 0
            if data["setup_wns_ns"] is not None else None),
        "hold_pass": (data["hold_wns_ns"] >= 0 and data["hold_tns_ns"] == 0 and data["hold_violations"] == 0
                      if data["hold_wns_ns"] is not None else None),
        "detail_route_drc_markers": drc,
        "detail_route_wirelength_um": drt.get("detailedroute__route__wirelength"),
        "extracted_net_capacitance_pf": spef_capacitance(result / "6_final.spef"),
        "die_outline_um": die_box(result / "6_final.def"),
        "mapped_area_um2": synth.get("synth__design__instance__area__stdcell"),
        "mapped_cell_count": synth.get("synth__design__instance__count__stdcell"),
        "mapped_cell_types": dict(sorted(cell_counts.items())),
        "mapped_xor_xnor_count": sum(n for cell, n in cell_counts.items() if re.search(r"__(?:xor|xnor)", cell))
        if cell_counts else None,
        "zero_wire_setup_hold_ns": {kind: float(value) for kind, value in SLACK.findall(log_text)},
        "global_placement_semantic_sha256": digest(placement) if placement.is_file() else None,
        "input_fingerprint": digest(directory / "inputs.json"),
        "artifact_sha256": artifacts, "exit": exit_code, "stop_reason": reason,
        "evidence_class": "ROUTED_TOOL_RESULT" if spec["mode"] == "route" else "MAPPED_TOOL_SCREEN",
    }


def run_job(root, job, *, config, source, seed, period, top, mode, group, switches=(), qualification=None):
    if qualification is not None and qualification["status"] != "PASS":
        raise ValueError(f"Functional qualification failed for {job}")
    directory = root / "eda" / job
    receipt = directory / "record.json"
    spec = {"job": job, "top": top, "seed": seed, "clock_period_ns": period, "mode": mode, "group": group,
            "image": PHYSICAL["image"], "pvt": PHYSICAL["pvt"], "liberty_sha256": PHYSICAL["liberty_sha256"],
            "switches": list(switches), "config": config,
            "qualification": qualification, "source_sha256": {
                display_path(path, source): digest(path) for path in sorted(source.rglob("*")) if path.is_file()
            },
            "flow_sha256": {path.name: digest(path) for path in sorted(EDA.iterdir()) if path.is_file()}}
    if receipt.is_file():
        past = read_json(receipt)
        if read_json(directory / "inputs.json") != spec:
            raise ValueError(f"Job {job} has an existing receipt for different inputs")
        if any(digest(directory / file) != key for file, key in past["artifact_sha256"].items()):
            raise ValueError(f"Job {job} has a conflicting raw artifact")
        return past
    if directory.exists():
        raise ValueError(f"Interrupted attempt retained at {directory}. Resume with a distinct job ID.")
    limit = min(int(remaining(root)) - 15, BUDGET[f"{'route' if mode == 'route' else 'synthesis'}_timeout_seconds"])
    before = storage(root)
    if limit < 30 or not storage_ok(before):
        raise RuntimeError("Campaign time or storage reserve crossed before job launch")
    directory.mkdir(parents=True)
    write_json(directory / "inputs.json", spec)
    name = "greens-p3-" + hashlib.sha256(job.encode()).hexdigest()[:16]
    args = container(name, limit, "/phase3/flow.sh", mounts=(
        (EDA, "/phase3:ro"), (directory, "/campaign-run"), (source, "/rev2-repo:ro"),
    ), args=(PHYSICAL["liberty_sha256"], PHYSICAL["platform_config_sha256"], mode, config, top,
             f"seed{seed}", str(period), str(seed), *switches))
    start, reason = time.monotonic(), None
    peak = before
    print(f"{job} started at seed {seed}, {period:g} ns ({mode})", flush=True)
    with (directory / "flow.log").open("wb") as log:
        with subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT) as proc:
            try:
                while proc.poll() is None:
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        sample = storage(root)
                        if sample["retained_bytes"] > peak["retained_bytes"]:
                            peak = sample
                        if not storage_ok(sample) or sample["retained_bytes"] - before["retained_bytes"] >= (
                            BUDGET["temporary_bytes"] - (1 << 30)
                        ):
                            reason = "Sampled storage ceiling or drive reserve crossed"
                        elif time.monotonic() - start >= limit + 12:
                            reason = "Docker time limit exceeded"
                        if reason:
                            break
            finally:
                if proc.poll() is None:
                    run_logged(wsl("docker", "stop", "-t", "5", name), directory / "stop.log", 12)
                    proc.kill()
                    proc.wait(timeout=10)
    after = storage(root)
    peak = max(peak, after, key=lambda sample: sample["retained_bytes"])
    seconds = time.monotonic() - start
    write_json(directory / "flow.command.json", {"argv": args, "exit": proc.returncode, "seconds": seconds})
    row = {"spec": spec, "sampled_storage_peak": peak, "runtime_seconds": seconds}
    row.update(physical_metrics(directory, spec, proc.returncode, reason))
    write_json(receipt, row)
    print(f"{job}: {row['eligibility']} ({seconds:.1f}s)", flush=True)
    return row


def parent_source(raw):
    parent_root = raw.parent / "phase2_plus"
    frozen = parent_root / "A02/attempt-1"
    receipt = read_json(frozen / "inputs.json")
    ledger = read_json(parent_root / "campaign.json")
    recorded = ledger["jobs"]["A02"]["attempts"][-1]["artifact_sha256"]
    if digest(frozen / "inputs.json") != recorded["inputs.json"]:
        raise ValueError("Source inventory conflicts with the Phase II+ A02 receipt")
    source = frozen / "source"
    actual = {display_path(path, source): digest(path) for path in sorted(source.rglob("*")) if path.is_file()}
    if actual != receipt["source_sha256"]:
        raise ValueError("Phase II+ source bytes conflict with the frozen reconstruction")
    return source, frozen, recorded


def verify_parent_pair(raw):
    _, frozen, recorded = parent_source(raw)
    pair = {}
    for arch, top in PARENT_TOPS.items():
        files = results_directory(frozen / arch, top, 17)
        ids = {}
        needed = [*(files / name for name in PHYSICAL["required_route_artifacts"]),
                  files / "3_3_place_gp.odb", files / "6_final.def",
                  frozen / arch / f"logs/sky130hd/{top}/seed17/6_report.json",
                  frozen / arch / f"logs/sky130hd/{top}/seed17/5_2_route.json"]
        for path in needed:
            relative = display_path(path, frozen)
            key = digest(path)
            if key != recorded[relative]:
                raise ValueError(f"Frozen A02 routed artifact conflict: {relative}")
            ids[relative] = key
        pair[arch] = {"physical_identity": f"PHASE2_PLUS_RECONSTRUCTED_BASELINE_R1/{top}/seed17",
                      "artifact_sha256": ids}
    return pair


def replicate(root):
    source, _, _ = parent_source(root)
    receipt = root / "phase2-parent.json"
    verified = verify_parent_pair(root)
    if receipt.is_file() and read_json(receipt) != verified:
        raise ValueError("Parent pair changed since verification")
    if not receipt.is_file():
        write_json(receipt, verified)
    for test in PHYSICAL["replication"]:
        seed, period = test["seed"], test["clock_period_ns"]
        for arch, top in PARENT_TOPS.items():
            job = f"replication-{arch}-seed{seed}-{period:g}ns"
            run_job(root, job, config=f"/rev2-repo/scripts/revision2/configs/{arch}.mk",
                    source=source, seed=seed, period=period, top=top, mode="route", group="G01")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    parser.add_argument("action", choices=("status", "replicate", "preflight"))
    options = parser.parse_args()
    root = options.raw.resolve()
    if options.action == "status":
        print(json.dumps(state(root) | {"remaining_seconds": remaining(root), "storage": storage(root)}, indent=2))
        return
    with worker_lock(root):
        state(root, initialize=True)
        if options.action == "replicate":
            replicate(root)
        else:
            args = container("greens-p3-preflight", 50, "/phase3/flow.sh", mounts=((EDA, "/phase3:ro"),),
                             args=(PHYSICAL["liberty_sha256"], PHYSICAL["platform_config_sha256"], "preflight"))
            if run_logged(args, root / "preflight.log", 62) != 0:
                raise SystemExit("Pinned EDA preflight failed")


if __name__ == "__main__":
    main()
