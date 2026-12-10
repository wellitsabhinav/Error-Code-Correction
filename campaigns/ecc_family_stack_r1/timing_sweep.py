#!/usr/bin/env python3
"""Re-evaluate archived routes at new clock constraints with fixed geometry and extraction."""

import argparse
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
import re
import shutil
import time

from layout import CAMPAIGN, CANDIDATES, FLOW, PLATFORMS, digest, docker, read_json, remaining
from layout import result_root, run_logged, utcnow, write_json


PERIODS_NS = (10, 25, 50, 75)
PER_CASE_SECONDS = 85
TAIL_SECONDS = 600
CONTROLS = ("timing_sweep.py", "timing_sweep.sh", "timing_sweep.tcl")
ARTIFACTS = ("6_final.odb", "6_final.sdc", "6_final.spef")
CLOCK = re.compile(rb"(?m)^(create_clock[ \t]+-name[ \t]+clk_i[ \t]+-period[ \t]+)([0-9.]+)(?=\s)")


def timings(platform):
    node = PLATFORMS[platform]
    yield "nominal", node
    if platform == "asap7":
        yield "ss_fixed_tt_rc", node["sensitivity"]


def clock_constraint(sdc, platform, period_ns):
    data = sdc.read_bytes()
    matches = list(CLOCK.finditer(data))
    scale = 1000 if PLATFORMS[platform]["time_unit"] == "ps" else 1
    if len(matches) != 1 or float(matches[0][2]) != FLOW["period_ns"] * scale:
        raise ValueError(f"Expected one clock at the declared period in {sdc}")
    return data if period_ns == FLOW["period_ns"] else CLOCK.sub(
        lambda match: match[1] + f"{period_ns * scale:g}".encode("ascii"), data)


def sweep(args, raw, parent, row, view, label, pvt, deadline):
    platform, name, top = (row[key] for key in ("platform", "candidate", "top"))
    root = result_root(parent, view, platform, top)
    receipt = row["layout_views"][view]
    options = {path: digest(root / path) for path in ARTIFACTS}
    if any(receipt["sha256"].get((root / path).relative_to(parent).as_posix()) != sha for path, sha in options.items()):
        raise ValueError(f"STA dependency differs from the layout receipt for {root}")
    dest = raw / platform / name / view / label
    dest.mkdir(parents=True)
    for source in CONTROLS:
        shutil.copyfile(args / source, dest / source)
    for period in PERIODS_NS:
        (dest / f"clock_{period}.sdc").write_bytes(clock_constraint(root / "6_final.sdc", platform, period))
    libs = [f"platforms/{platform}/{path}" for path in pvt["libraries"]]
    (dest / "libraries.sha256").write_text("".join(f"{sha}  {path}\n" for path, sha in zip(libs, pvt["libraries"].values(), strict=True)),
                                         encoding="ascii", newline="\n")
    seconds = remaining(deadline, PER_CASE_SECONDS) - 7
    status = None
    if seconds > 3:
        path = f"/layout/{view}/results/{platform}/{top}/base"
        env = ("--env", f"FAMILY_RESULT={path}", "--env", "FAMILY_LIBS=" + " ".join(
            f"/OpenROAD-flow-scripts/flow/{lib}" for lib in libs))
        command = docker(FLOW["image"], seconds, ((parent, "/layout:ro"), (dest, "/work")), "/bin/bash",
                         ("/work/timing_sweep.sh", *map(str, PERIODS_NS)), memory="680m")
        index = command.index("--entrypoint")
        command[index:index] = env
        status = run_logged(command, dest / "batch.log", seconds + 6)
    write_json(dest / "receipt.json", {"corner": label, "container_exit": status, "input_sha256": options,
                                       "libraries": pvt["libraries"], "voltage_v": pvt["voltage_v"],
                                       "temperature_c": pvt["temperature_c"], "periods_ns": PERIODS_NS,
                                       "sdc_sha256": {str(ns): digest(dest / f"clock_{ns}.sdc") for ns in PERIODS_NS}})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    opts = parser.parse_args()
    raw = opts.raw.resolve()
    dest = raw / "timing_sensitivity"
    dest.mkdir()
    prior = read_json(raw / "layout_run.json")
    start = utcnow()
    deadline = datetime.fromisoformat(prior["deadline_utc"]) + timedelta(seconds=TAIL_SECONDS)
    write_json(dest / "run.json", {"started_utc": start.isoformat(), "deadline_utc": deadline.isoformat(),
                                   "max_case_seconds": PER_CASE_SECONDS, "source_sha256": {name: digest(CAMPAIGN / name) for name in CONTROLS}})
    pending = list(product(FLOW["platform_order"], CANDIDATES))
    while pending and remaining(deadline, 2) > 0:
        ready = []
        for platform, name in pending:
            parent = raw / "layouts" / platform / name
            status = parent / "case.json"
            if not status.is_file():
                continue
            row = read_json(status)
            for view, roll in row["layout_views"].items():
                required = result_root(parent, view, platform, row["top"])
                if roll["exit"] != 0 or not all((required / file).is_file() for file in ARTIFACTS):
                    continue
                for label, corner in timings(platform):
                    sweep(CAMPAIGN, dest, parent, row, view, label, corner, deadline)
            ready.append((platform, name))
        pending = [pair for pair in pending if pair not in ready]
        if pending:
            time.sleep(4)
    write_json(dest / "finished.json", {"finished_utc": utcnow().isoformat(), "unavailable_layouts": pending})


if __name__ == "__main__":
    main()
