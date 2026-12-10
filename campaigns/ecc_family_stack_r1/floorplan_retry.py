#!/usr/bin/env python3
"""Run one predeclared density sensitivity after the SKY130 BCH route timed out."""

import argparse
from datetime import timedelta
from pathlib import Path
import shutil

from activity import measure, simulator
from layout import CAMPAIGN, FINALS, FLOW, LIMITS, PLATFORMS, case_records, configure, digest, docker
from layout import read_json, result_root, run_logged, utcnow, write_json


PLATFORM = "sky130hd"
CANDIDATE = "bch78"
CORE_UTILIZATION_PERCENT = 22
PLACE_DENSITY = 0.46
ROUTE_SECONDS = 1260


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("runtime", type=Path)
    args = parser.parse_args()
    physical = args.raw.resolve()
    primary = physical / "layouts" / PLATFORM / CANDIDATE / "case.json"
    if read_json(primary)["tool_exit"] != 124:
        raise ValueError("This sensitivity requires the original SKY130 BCH route timeout")
    raw = physical / "floorplan_retry"
    raw.mkdir()
    shutil.copyfile(Path(__file__), raw / "floorplan_retry.py")
    source = read_json(physical / "layout_run.json")
    inputs = physical / "inputs"
    for relative, sha in source["source_sha256"].items():
        if digest(inputs / relative) != sha:
            raise ValueError(f"Source differs from the primary route at {relative}")
    start = utcnow()
    write_json(raw / "run.json", {"identity": "sky130_bch_lower_density_r1", "started_utc": start.isoformat(),
                                 "deadline_utc": (start + timedelta(seconds=ROUTE_SECONDS + 2 * LIMITS["max_activity_seconds_per_layout"])).isoformat(),
                                 "core_utilization_percent": CORE_UTILIZATION_PERCENT, "place_density": PLACE_DENSITY,
                                 "platform": PLATFORM, "candidate": CANDIDATE, "max_route_seconds": ROUTE_SECONDS,
                                 "parent_case_sha256": digest(primary)})
    case = raw / "layouts" / PLATFORM / CANDIDATE
    top, libs, fill = configure(case, PLATFORM, CANDIDATE)
    config = case / "config.mk"
    text = config.read_text(encoding="ascii")
    for key, old, new in (("CORE_UTILIZATION", FLOW["utilization_percent"], CORE_UTILIZATION_PERCENT),
                          ("PLACE_DENSITY", FLOW["place_density"], PLACE_DENSITY)):
        line = f"export {key} = {old}\n"
        if text.count(line) != 1:
            raise ValueError(f"Expected a single primary {key} declaration")
        text = text.replace(line, f"export {key} = {new}\n")
    config.write_text(text, encoding="ascii", newline="\n")
    if PLATFORMS[PLATFORM]["time_unit"] != "ns" or PLATFORMS[PLATFORM]["load_unit"] != "pF":
        raise ValueError("Unexpected SKY130 unit boundary")
    command = docker(FLOW["image"], ROUTE_SECONDS - 8, ((case, "/case"), (inputs, "/inputs:ro")), "/bin/bash",
                     ("/inputs/layout_flow.sh", PLATFORM, top, str(FLOW["seed"]), str(FLOW["period_ns"]),
                      str(FLOW["io_delay_ns"]), str(FLOW["output_load_ff"] / 1000), str(int(fill)),
                      str(LIMITS["container_cores"]), *libs))
    status = run_logged(command, case / "container.log", ROUTE_SECONDS - 1)
    row = {"platform": PLATFORM, "candidate": CANDIDATE, "top": top, "tool_exit": status,
           "layout_views": case_records(case, PLATFORM, top), "config_sha256": digest(config)}
    write_json(case / "case.json", row)
    runtime = simulator(args.runtime.resolve())
    for view, settings in row["layout_views"].items():
        result = result_root(case, view, PLATFORM, top)
        if settings["exit"] == 0 and all((result / path).is_file() for path in FINALS):
            measure(raw, case, row, view, runtime)
    write_json(raw / "finished.json", {"finished_utc": utcnow().isoformat()})
    print("SKY130 BCH density sensitivity", status, {view: settings["exit"] for view, settings in row["layout_views"].items()}, flush=True)


if __name__ == "__main__":
    main()
