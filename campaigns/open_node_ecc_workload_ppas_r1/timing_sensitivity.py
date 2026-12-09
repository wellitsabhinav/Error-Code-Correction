#!/usr/bin/env python3
"""Check additional clock constraints on the same immutable routed layouts."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import zipfile

from analyze_study import timing_pass
from measure_workload import (
    CAMPAIGN, EXECUTION, PARENT_CONTRACT, corners, digest, extract_case, guest_path, parent_cases,
    read_json, run_logged, time_left, utcnow, wsl, write_json,
)
from reproduce import value


PERIODS_NS = (4.0, 7.5, 12.5)
TOTAL_SECONDS = 240
CASE_SECONDS = 40
WORKERS = 2
SOURCES = ("timing_sensitivity.py", "timing_sensitivity.sh", "timing_sensitivity.tcl")
CLOCK = re.compile(rb"(?m)^(create_clock -name clk_i -period )([\d.]+)( \[get_ports \{clk_i\}\])")


def clock_constraints(original, period_ns, platform):
    scale = 1000 if PARENT_CONTRACT["platform"][platform]["time_unit"] == "ps" else 1
    matches = list(CLOCK.finditer(original))
    if len(matches) != 1 or float(matches[0][2]) != EXECUTION["clock_period_ns"] * scale:
        raise ValueError("Unexpected parent clock definition")
    m = matches[0]
    return original[:m.start(2)] + f"{period_ns * scale:g}".encode("ascii") + original[m.end(2):]


def timing_case(case, platform, deadline):
    original = (case / "6_final.sdc").read_bytes()
    labels = [f"{period:g}ns" for period in PERIODS_NS]
    for label, period in zip(labels, PERIODS_NS, strict=True):
        (case / f"{label}.sdc").write_bytes(clock_constraints(original, period, platform))
    outcomes = {}
    for corner, spec in corners(platform):
        path = case / corner
        path.mkdir()
        checks = "".join(f"{sha}  platforms/{platform}/{library}\n" for library, sha in spec["libraries"].items())
        (path / "libraries.sha256").write_text(checks, encoding="ascii", newline="\n")
        seconds = time_left(deadline, CASE_SECONDS) - 5
        outcomes[corner] = None
        if seconds > 0:
            command = wsl("docker", "run", "--pull", "never", "--rm", "--network", "none",
                          "--cpus", "1", "--memory", "3072m", "--memory-swap", "3072m",
                          "--pids-limit", "192", "--volume", f"{guest_path(case)}:/case",
                          "--volume", f"{guest_path(CAMPAIGN)}:/control:ro", "--entrypoint", "/usr/bin/timeout",
                          EXECUTION["image"], "--kill-after=3s", f"{seconds}s", "/bin/bash",
                          "/control/timing_sensitivity.sh", corner, *labels)
            outcomes[corner] = run_logged(command, path / "batch.log", seconds + 4)
    write_json(case / "status.json", outcomes)
    print(platform, case.name, outcomes, flush=True)


def run(parent, out):
    cohort = parent_cases(parent)
    started = utcnow()
    deadline = started + timedelta(seconds=TOTAL_SECONDS)
    out.mkdir(parents=True)
    source = out / "as_executed"
    source.mkdir()
    for name in SOURCES:
        (source / name).write_bytes((CAMPAIGN / name).read_bytes())
    write_json(out / "run.json", {"sources": {name: digest(source / name) for name in SOURCES},
                                 "periods_ns": PERIODS_NS, "started_utc": started.isoformat(),
                                 "deadline_utc": deadline.isoformat(), "image": EXECUTION["image"]})
    cases = []
    with zipfile.ZipFile(parent) as archive:
        for row in cohort:
            case = out / row["platform"] / row["architecture"]
            case.mkdir(parents=True)
            identity = extract_case(archive, row, case)
            write_json(case / "identity.json", identity)
            cases.append((case, row["platform"]))
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = [pool.submit(timing_case, case, platform, deadline) for case, platform in cases]
        for result in futures:
            result.result()


def normalized_report(path, unit):
    end_marker = "NODE_FIXED_ROUTE_TIMING_COMPLETE"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.rstrip().endswith(end_marker):
        return None
    if not re.search(rf"(?m)^\s*time\s+1{unit}\s*$", text):
        raise ValueError(f"Conflicting timing units in {path}")
    scale = 1e-3 if unit == "ps" else 1
    timing = {}
    for kind, sense in (("setup", "max"), ("hold", "min")):
        for label, command in (("wns_ns", "worst slack"), ("tns_ns", "tns")):
            result = value(text, f"{command} {sense}")
            timing[f"{kind}_{label}"] = None if result is None else scale * result
        timing[f"{kind}_violations"] = value(text, f"NODE_{kind.upper()}_VIOLATIONS", int)
    return timing


def derive(parent, raw):
    cohort = parent_cases(parent)
    receipt = read_json(raw / "run.json")
    if (set(receipt["sources"]) != set(SOURCES) or receipt["periods_ns"] != list(PERIODS_NS)
            or receipt["image"] != EXECUTION["image"]):
        raise ValueError("Unexpected fixed-route timing contract")
    for name, sha in receipt["sources"].items():
        if digest(raw / "as_executed" / name) != sha or digest(CAMPAIGN / name) != sha:
            raise ValueError(f"Fixed-route timing source differs for {name}")
    cases = []
    with zipfile.ZipFile(parent) as archive, TemporaryDirectory() as temp:
        for row in cohort:
            platform, architecture = row["platform"], row["architecture"]
            folder = raw / platform / architecture
            parent_identity = extract_case(archive, row, Path(temp))
            if (parent_identity != read_json(folder / "identity.json")
                    or any(digest(folder / path) != sha for path, sha in parent_identity["inputs_sha256"].items())):
                raise ValueError(f"Conflicting routed inputs at {folder}")
            original = (folder / "6_final.sdc").read_bytes()
            for replay, spec in corners(platform):
                point = folder / replay
                libraries = spec["libraries"]
                checks = "".join(f"{sha}  platforms/{platform}/{lib}\n" for lib, sha in libraries.items())
                if (point / "libraries.sha256").read_text(encoding="ascii") != checks:
                    raise ValueError(f"Timing Liberty manifest differs at {point}")
                transcript = point / "batch.log"
                batch = transcript.read_text(encoding="utf-8", errors="replace") if transcript.is_file() else ""
                verified_libraries = all(f"platforms/{platform}/{lib}: OK" in batch for lib in libraries)
                for period in PERIODS_NS:
                    label = f"{period:g}ns"
                    sdc = folder / f"{label}.sdc"
                    if sdc.read_bytes() != clock_constraints(original, period, platform):
                        raise ValueError(f"Extra timing constraints changed at {sdc}")
                    marker = point / f"{label}.exit"
                    status = int(marker.read_text(encoding="ascii")) if marker.is_file() else None
                    unit = PARENT_CONTRACT["platform"][platform]["time_unit"]
                    timing = normalized_report(point / f"{label}.log", unit) if verified_libraries and status == 0 else None
                    setup, hold = timing_pass(timing, "setup"), timing_pass(timing, "hold")
                    cases.append({"platform": platform, "architecture": architecture, "replay_corner": replay,
                                  "parent_attempt": parent_identity["parent_attempt"], "period_ns": period,
                                  "sdc_sha256": digest(sdc), "timing": timing, "setup_pass": setup, "hold_pass": hold,
                                  "parent_flow_completed": parent_identity["full_flow_exit"] == 0,
                                  "power_at_this_clock_w": None, "energy_at_this_clock_j": None})
    return {"campaign": "open_node_fixed_route_timing_r1", "image": receipt["image"], "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent_archive", type=Path)
    parser.add_argument("raw", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", action="store_true")
    action.add_argument("--check", action="store_true")
    action.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.run:
        run(args.parent_archive, args.raw.resolve())
    else:
        results = derive(args.parent_archive, args.raw)
        if args.check:
            if results != read_json(CAMPAIGN / "timing_results.json"):
                parser.error("The fixed-route timing results differ from the reports")
            print(f"Verified {len(results['cases'])} additional clock and corner cases")
        else:
            write_json(args.output, results)


if __name__ == "__main__":
    main()
