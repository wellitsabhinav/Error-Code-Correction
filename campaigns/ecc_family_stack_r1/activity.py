#!/usr/bin/env python3
"""Measure a fresh checked VCD for every admitted route view."""

import argparse
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
import re
import shutil
import time

from layout import (
    CAMPAIGN, CANDIDATES, CONTRACT, FINALS, FLOW, LIMITS, PLATFORMS, digest, docker, read_json, remaining,
    result_root, run_logged, utcnow, write_json,
)
from reference import TEST, workload_vectors
from verify_codecs import BENCH, compile_bench, run_vectors, simulator


CONTROLS = ("activity.py", "activity.sh", "activity.tcl", "reference.py", "verify_codecs.py", BENCH.name)
OPERATIONS = TEST["operations"]
VIEWS = ("unfilled", "filled")


def measured_window_ps(waveform):
    first = last = unit = None
    with waveform.open(encoding="ascii") as stream:
        for line in stream:
            if line.startswith("$timescale"):
                match = re.search(r"(\d+)\s*(ps|ns)\b", line) or re.search(r"(\d+)\s*(ps|ns)\b", next(stream, ""))
                if match:
                    unit = int(match[1]) * (1 if match[2] == "ps" else 1000)
            if line.startswith("#"):
                last = int(line[1:])
                if first is None:
                    first = last
    return (last - first) * unit if None not in (first, last, unit) else None


def verify_window(directory, operation, status):
    wave = directory / "activity.vcd"
    n = TEST["measured_cycles"] if not operation.startswith("idle_") else 0
    ns = TEST["measured_cycles"] * FLOW["period_ns"]
    marker = f"GREENS_ACTIVITY_PASS admitted={n} completed={n} window_ns={ns}"
    if (status != 0 or not wave.is_file()
            or marker not in (directory / "simulation.log").read_text(encoding="utf-8", errors="replace").splitlines()
            or measured_window_ps(wave) != ns * 1000):
        return None
    return {"completed": n, "window_ns": ns, "wave_sha256": digest(wave)}


def libs(platform):
    return [f"/OpenROAD-flow-scripts/flow/platforms/{platform}/{library}" for library in PLATFORMS[platform]["libraries"]]


def run_container(case, stage, script_args, log, deadline, env=()):
    seconds = remaining(deadline, LIMITS["max_activity_seconds_per_layout"]) - 7
    if seconds < 1:
        return None
    command = docker(FLOW["image"], seconds, ((case, "/layout:ro"), (stage, "/work"), (CAMPAIGN, "/control:ro")),
                     "/bin/bash", ("/control/activity.sh", *script_args), memory="1024m")
    # Insert environment flags before the image argument.
    index = command.index("--entrypoint")
    command[index:index] = [arg for item in env for arg in ("--env", item)]
    return run_logged(command, log, seconds + 6)


def cell_models(out, case, platform, deadline):
    output = out / "cell_models" / platform
    if not output.is_dir():
        output.mkdir(parents=True)
        code = run_container(case, output, ("models", *libs(platform)), output / "models.log", deadline)
        write_json(output / "receipt.json", {"exit": code, "sha256": digest(output / "cell_models.v") if code == 0 else None,
                                            "libraries": PLATFORMS[platform]["libraries"]})
    receipt = read_json(output / "receipt.json")
    return output / "cell_models.v" if receipt["exit"] == 0 else None


def measure(out, case, row, view, tools):
    platform, name, top = row["platform"], row["candidate"], row["top"]
    dest = out / "activity" / platform / name / view
    dest.mkdir(parents=True)
    started = utcnow()
    deadline = started + timedelta(seconds=LIMITS["max_activity_seconds_per_layout"])
    raw = result_root(case, view, platform, top)
    source = row["layout_views"][view]["sha256"]
    for filename in FINALS:
        path = raw / filename
        if source.get(path.relative_to(case).as_posix()) != digest(path):
            raise ValueError(f"Layout source differs for {path}")
    models = cell_models(out, case, platform, deadline)
    executable = dest / "codec.vvp"
    status = {"started_utc": started.isoformat(), "deadline_utc": deadline.isoformat(), "windows": {}}
    status["compile_exit"] = compile_bench(name, [raw / "6_final.v", models], executable, tools,
                                            dest / "compile.log") if models else None
    gates = []
    if status["compile_exit"] == 0:
        status["cell_models_sha256"] = digest(models)
        status["netlist_sha256"] = digest(raw / "6_final.v")
        for op in OPERATIONS:
            window = dest / op
            window.mkdir()
            vectors = window / "vectors.txt"
            sequence = list(workload_vectors(name, op))
            warmup = TEST["warmup_cycles"]
            vectors.write_text("".join(sequence[-warmup:] + sequence), encoding="ascii", newline="\n")
            seconds = remaining(deadline, 30)
            code = run_vectors(executable, vectors, tools, len(sequence), warmup, not op.startswith("idle_"),
                               window / "simulation.log", seconds, window / "activity.vcd") if seconds else None
            checked = verify_window(window, op, code)
            status["windows"][op] = {"simulation_exit": code, "observation": checked, "vectors_sha256": digest(vectors)}
            if checked:
                gates.append(op)
        path = f"/layout/{view}/results/{platform}/{top}/base"
        env = (f"FAMILY_LIBS={' '.join(libs(platform))}", f"FAMILY_RESULT={path}", f"FAMILY_PLATFORM={platform}")
        status["replay_exit"] = run_container(case, dest, ("replay", *gates), dest / "batch.log", deadline, env) if gates else None
    executable.unlink(missing_ok=True)
    write_json(dest / "receipt.json", status)
    print(platform, name, view, f"{len(gates)} checked windows", status.get("replay_exit"), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("runtime", type=Path)
    args = parser.parse_args()
    root = args.raw.resolve()
    tools = simulator(args.runtime.resolve())
    controls = root / "activity_controls"
    controls.mkdir()
    for name in CONTROLS:
        shutil.copyfile(CAMPAIGN / name, controls / name)
    write_json(controls / "receipt.json", {"source_sha256": {name: digest(controls / name) for name in CONTROLS},
                                          "runtime_sha256": {name: digest(path) for name, path in tools.items()
                                                             if path.is_file()}})
    state = read_json(root / "layout_run.json")
    deadline = datetime.fromisoformat(state["deadline_utc"])
    pending = list(product(FLOW["platform_order"], CANDIDATES))
    while pending:
        ready = []
        for platform, name in pending:
            case = root / "layouts" / platform / name
            receipt = case / "case.json"
            if receipt.is_file():
                row = read_json(receipt)
                for view in VIEWS:
                    if row["layout_views"][view]["exit"] == 0:
                        measure(root, case, row, view, tools)
                ready.append((platform, name))
        pending = [pair for pair in pending if pair not in ready]
        if not pending or not remaining(deadline, 2) or (root / "layout_finished.json").is_file():
            break
        time.sleep(4)
    write_json(root / "activity_finished.json", {"finished_utc": utcnow().isoformat(),
                                                  "unavailable_layouts": pending})


if __name__ == "__main__":
    main()
