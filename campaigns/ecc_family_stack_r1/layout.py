#!/usr/bin/env python3
"""Run the matched k=64 codec comparisons in a fresh WSL-native directory."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from itertools import product
from pathlib import Path
import shutil
import subprocess
import sys


CAMPAIGN = Path(__file__).resolve().parent
ROOT = CAMPAIGN.parents[1]
sys.path.insert(0, str(ROOT))

from research.phase3.common import digest, guest_path, read_json, run_logged, utcnow, wsl, write_json


CONTRACT = read_json(CAMPAIGN / "contract.json")
FLOW = CONTRACT["flow"]
LIMITS = CONTRACT["limits"]
CANDIDATES = CONTRACT["candidates"]
PRIOR = read_json(ROOT / CONTRACT["pinned_contracts"]["platform"])
PLATFORMS = PRIOR["platform"]
BOUNDARY = "scripts/gate04/rtl/gate04_boundaries.sv"
HDL = {
    "hsiao": (*PRIOR["rtl"]["hsiao"]["sources"], BOUNDARY),
    "bch78": ("asic/rtl/bch/bch_78_64_t2_v1.sv", BOUNDARY),
    "polar128": ("polar_128_64.sv",),
}
CONTROLS = ("contract.json", "layout.py", "layout_flow.sh", "polar_128_64.sv")
FINALS = ("6_final.odb", "6_final.v", "6_final.sdc", "6_final.def", "6_final.spef")


def remaining(deadline, cap):
    return max(0, min(cap, int((deadline - utcnow()).total_seconds())))


def docker(image, seconds, mounts, script, args=(), memory=None):
    memory = memory or f"{LIMITS['container_memory_mib']}m"
    return wsl("docker", "run", "--rm", "--pull", "never", "--network", "none", "--platform", "linux/amd64",
               "--cpus", str(LIMITS["container_cores"]), "--memory", memory, "--memory-swap", memory,
               "--pids-limit", "192", "--tmpfs", "/tmp:rw,exec,nosuid,size=512m",
               *(part for path, dest in mounts for part in ("--volume", f"{guest_path(path)}:{dest}")),
               "--entrypoint", "/usr/bin/timeout", image, "--kill-after=5s", f"{seconds}s", script, *args)


def checked_parent_input(relative, target):
    source = ROOT / relative
    prior = subprocess.check_output(["git", "-c", f"safe.directory={ROOT}", "show",
                                     f"{CONTRACT['parent_commit']}:{relative}"], cwd=ROOT)
    if prior.replace(b"\r\n", b"\n") != source.read_bytes().replace(b"\r\n", b"\n"):
        raise ValueError(f"Parent source differs at {relative}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def snapshot(out):
    inputs = out / "inputs"
    inputs.mkdir()
    for name in CONTROLS:
        shutil.copyfile(CAMPAIGN / name, inputs / name)
    for source in sorted({name for design in HDL.values() for name in design} - {"polar_128_64.sv"}):
        checked_parent_input(source, inputs / source)
    for role, relative in CONTRACT["pinned_contracts"].items():
        checked_parent_input(relative, inputs / ("platform_contract.json" if role == "platform" else Path(relative).name))
    checked_parent_input("campaigns/open_node_ecc_leakage_r1/constraint.sdc", inputs / "constraint.sdc")
    return {p.relative_to(inputs).as_posix(): digest(p) for p in sorted(inputs.rglob("*")) if p.is_file()}


def configure(path, platform, candidate):
    tech = PLATFORMS[platform]
    top = CANDIDATES[candidate]["top"]
    folder = f"platforms/{platform}"
    libraries = {f"{folder}/{name}": sha for name, sha in tech["libraries"].items()}
    pinned = {f"{folder}/config.mk": tech["config_sha256"], **libraries,
              "scripts/density_fill.tcl": FLOW["fill_engine_sha256"]}
    fill = FLOW["fill_sha256"].get(platform)
    if fill:
        pinned[f"{folder}/fill.json"] = fill
    path.mkdir(parents=True)
    lines = [f"export DESIGN_NAME = {top}", f"export PLATFORM = {platform}",
             f"export CORNER = {FLOW['corner']}", f"export TEMPERATURE = {tech['temperature_c']}C",
             f"export VOLTAGE = {tech['voltage_v']}", "export SDC_FILE = /inputs/constraint.sdc",
             "export ADDER_MAP_FILE :=", "export CORE_ASPECT_RATIO = 1",
             f"export CORE_UTILIZATION = {FLOW['utilization_percent']}",
             f"export CORE_MARGIN = {FLOW['core_margin_um'][platform]}",
             f"export PLACE_DENSITY = {FLOW['place_density']}",
             "export VERILOG_FILES = " + " ".join(f"/inputs/{name}" for name in HDL[candidate]),
             "export LIB_FILES = " + " ".join(f"/OpenROAD-flow-scripts/flow/{name}" for name in libraries)]
    (path / "config.mk").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    (path / "tool-inputs.sha256").write_text("".join(f"{value}  {name}\n" for name, value in pinned.items()),
                                          encoding="ascii", newline="\n")
    return top, [f"/OpenROAD-flow-scripts/flow/{name}" for name in libraries], bool(fill)


def result_root(case, view, platform, top):
    return case / view / "results" / platform / top / "base"


def log_root(case, view, platform, top):
    return case / view / "logs" / platform / top / "base"


def case_records(case, platform, top):
    records = {}
    for view in ("unfilled", "filled"):
        exit_file = case / f"{view}.exit"
        result = result_root(case, view, platform, top)
        logs = log_root(case, view, platform, top)
        paths = [exit_file, case / f"{view}.log", logs / "6_report.json", logs / "6_report.log",
                 logs / "6_1_fill.log", logs / "5_2_route.json", result / "5_route.odb", result / "5_route.sdc",
                 result / "6_1_fill.odb", *(result / name for name in FINALS)]
        records[view] = {"exit": int(exit_file.read_text()) if exit_file.is_file() else None,
                         "sha256": {path.relative_to(case).as_posix(): digest(path)
                                    for path in paths if path.is_file()}}
    return records


def route_case(out, platform, candidate, deadline, mirror):
    case = out / "layouts" / platform / candidate
    top, libraries, fill = configure(case, platform, candidate)
    tech = PLATFORMS[platform]
    time_scale = 1000 if tech["time_unit"] == "ps" else 1
    cap_scale = 0.001 if tech["load_unit"] == "pF" else 1
    args = ("/inputs/layout_flow.sh", platform, top, str(FLOW["seed"]), f"{FLOW['period_ns'] * time_scale:g}",
            f"{FLOW['io_delay_ns'] * time_scale:g}", f"{FLOW['output_load_ff'] * cap_scale:g}",
            str(int(fill)), str(LIMITS["container_cores"]), *libraries)
    seconds = remaining(deadline, LIMITS["case_seconds"]) - 8
    exit_code = None
    if seconds > 0:
        print(platform, candidate, f"started with {seconds}s", flush=True)
        command = docker(FLOW["image"], seconds, ((case, "/case"), (out / "inputs", "/inputs:ro")), "/bin/bash", args)
        exit_code = run_logged(command, case / "container.log", seconds + 7)
    records = case_records(case, platform, top)
    write_json(case / "case.json", {"platform": platform, "candidate": candidate, "top": top,
                                   "tool_exit": exit_code, "layout_views": records,
                                   "config_sha256": digest(case / "config.mk")})
    if mirror is not None:
        proof = mirror / "layouts" / platform / candidate
        proof.mkdir(parents=True)
        names = {"case.json", "config.mk", "tool-inputs.sha256", "container.log", "container.command.json"}
        for row in records.values():
            names.update(row["sha256"])
        for name in sorted(names):
            if (case / name).is_file():
                target = proof / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(case / name, target)
    print(platform, candidate, {name: row["exit"] for name, row in records.items()}, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Freshly named raw directory")
    parser.add_argument("--mirror", type=Path, help="Fresh persistent copy of retained layout artifacts")
    args = parser.parse_args()
    out = args.output.resolve()
    start = utcnow()
    deadline = start + timedelta(seconds=LIMITS["campaign_seconds"])
    out.mkdir(parents=True)
    source_hashes = snapshot(out)
    mirror = args.mirror.resolve() if args.mirror else None
    if mirror is not None:
        mirror.mkdir(parents=True)
        shutil.copytree(out / "inputs", mirror / "inputs")
    candidates = ("polar128", "bch78", "hsiao")
    write_json(out / "layout_run.json", {"campaign": CONTRACT["id"], "source_sha256": source_hashes,
                                        "started_utc": start.isoformat(), "deadline_utc": deadline.isoformat(),
                                        "image": FLOW["image"]})
    if mirror is not None:
        shutil.copyfile(out / "layout_run.json", mirror / "layout_run.json")
    with ThreadPoolExecutor(max_workers=LIMITS["workers"]) as pool:
        jobs = [pool.submit(route_case, out, platform, design, deadline, mirror)
                for platform, design in product(FLOW["platform_order"], candidates)]
        for result in jobs:
            result.result()
    write_json(out / "layout_finished.json", {"finished_utc": utcnow().isoformat()})
    if mirror is not None:
        shutil.copyfile(out / "layout_finished.json", mirror / "layout_finished.json")


if __name__ == "__main__":
    main()
