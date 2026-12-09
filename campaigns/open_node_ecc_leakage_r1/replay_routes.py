#!/usr/bin/env python3
"""Reopen hash-verified extracted routes and optionally qualify two held states."""

import argparse
from datetime import timedelta
import json
from pathlib import Path
import re

from run_campaign import CAMPAIGN, CONTRACT, FLOW, PLATFORMS, write_text
from verify_service import BENCH, check_service
from research.phase3.common import digest, guest_path, run_logged, utcnow, wsl, write_json


def extracted_routes(attempts):
    for root in attempts:
        root = root.resolve()
        manifest = json.loads((root / "run_manifest.json").read_text(encoding="utf-8"))
        status = json.loads((root / "status.json").read_text(encoding="utf-8"))
        if manifest["contract_sha256"] != digest(CAMPAIGN / "contract.json") or manifest["tool_image"] != FLOW["image"]:
            raise ValueError(f"Unrecognized parent contract or image in {root.name}")
        for row in status["runs"]:
            tech, architecture = row["platform"], row["architecture"]
            source = root / "runs" / tech / architecture
            top = CONTRACT["rtl"][architecture]["top"]
            relative = f"results/{tech}/{top}/base"
            paths = [f"{relative}/{name}" for name in FLOW["finish_targets"]]
            if not all(path in row["artifacts"] for path in paths):
                continue
            for path in paths:
                if digest(source / path) != row["artifacts"][path]:
                    raise ValueError(f"Extracted artifact bytes differ in {root.name}/{tech}/{architecture}/{path}")
            yield root.name, source, relative, row, {path: row["artifacts"][path] for path in paths}


def docker(source, directory, result, libraries, mode, deadline, vcd=""):
    seconds = min(60, int((deadline - utcnow()).total_seconds()) - 5)
    if seconds < 1:
        return None
    command = wsl(
        "docker", "run", "--rm", "--pull", "never", "--network", "none",
        "--cpus", "1", "--memory", "3072m", "--memory-swap", "3072m", "--pids-limit", "192",
        "--tmpfs", "/tmp:rw,exec,nosuid,size=512m",
        "--volume", f"{guest_path(source)}:/layout:ro",
        "--volume", f"{guest_path(directory)}:/activity",
        "--volume", f"{guest_path(CAMPAIGN)}:/control:ro",
        "--env", f"NODE_RESULT=/layout/{result}", "--env", f"NODE_VCD={vcd}",
        "--entrypoint", "/usr/bin/timeout", FLOW["image"],
        "--kill-after=4s", f"{seconds}s", "/bin/bash", "/control/replay.sh", mode, *libraries,
    )
    return run_logged(command, directory / f"{mode}.log", seconds + 5)


def held_window_ps(path):
    first = last = None
    unit_ps = None
    with path.open(encoding="ascii") as stream:
        for line in stream:
            if line.startswith("$timescale"):
                match = re.search(r"(\d+)\s*(ps|ns)\b", line)
                if match is None:
                    match = re.search(r"(\d+)\s*(ps|ns)\b", next(stream, ""))
                if match is not None:
                    unit_ps = int(match[1]) * (1000 if match[2] == "ns" else 1)
            if line.startswith("#"):
                last = int(line[1:])
                if first is None:
                    first = last
    return None if first is None or unit_ps is None else (last - first) * unit_ps


def replay(output, attempt, source, result, row, artifact_hashes, held, deadline):
    platform, architecture = row["platform"], row["architecture"]
    directory = output / attempt / platform / architecture
    directory.mkdir(parents=True)
    tech = CONTRACT["platform"][platform]
    libraries = {f"{PLATFORMS}/{platform}/{name}": sha for name, sha in tech["libraries"].items()}
    write_text(directory / "library-inputs.sha256", "".join(f"{sha}  {name}\n" for name, sha in libraries.items()))
    receipt = {"parent_attempt": attempt, "platform": platform, "architecture": architecture,
               "artifact_sha256": artifact_hashes, "libraries": libraries, "states": []}
    write_json(directory / "inputs.json", receipt)
    receipt["extracted_exit"] = docker(source, directory, result, libraries, "extracted", deadline)
    if held:
        receipt["model_generation_exit"] = docker(source, directory, result, libraries, "models", deadline)
        if receipt["model_generation_exit"] == 0:
            netlist = source / result / "6_final.v"
            models = directory / "cell_models.v"
            for state in (0, 1):
                if utcnow() >= deadline:
                    break
                name = f"held_{state}"
                verification = check_service(architecture, directory / name, [netlist, models], held=state)
                waveform = directory / name / "held.vcd"
                window = held_window_ps(waveform) if waveform.is_file() else None
                status = dict(state=state, window_ps=window, useful_operations=0, verification=verification["status"],
                              activity_exit=None, waveform_sha256=verification["waveform_sha256"])
                if verification["status"] == "PASS" and window == 2_560_000:
                    status["activity_exit"] = docker(source, directory, result, libraries, name, deadline,
                                                    vcd=f"/activity/{name}/held.vcd")
                receipt["states"].append(status)
    receipt["report_sha256"] = {path.name: digest(path) for path in directory.glob("*.log")}
    write_json(directory / "receipt.json", receipt)
    print(attempt, platform, architecture, receipt["extracted_exit"], receipt.get("states"), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=Path, required=True, action="append")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--held", action="store_true", help="Simulate and annotate two clocked held states")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    started = utcnow()
    deadline = started + timedelta(seconds=460)
    controls = ("replay.sh", "replay.tcl", Path(__file__).name, "verify_service.py", BENCH.name)
    write_json(output / "manifest.json", {
        "started_utc": started.isoformat(), "deadline_utc": deadline.isoformat(),
        "tool_image": FLOW["image"], "controls": {name: digest(CAMPAIGN / name) for name in controls},
        "held_payloads": ["0000000000000000", "0123456789abcdef"] if args.held else [],
        "warmup_cycles": 16, "measurement_cycles": 256, "clock_period_ns": FLOW["period_ns"],
        "boundary": "Fixed extracted layout. Held clocked states contain zero useful operations.",
    })
    for args_for_route in extracted_routes(args.attempt):
        replay(output, *args_for_route, args.held, deadline)


if __name__ == "__main__":
    main()
