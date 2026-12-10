#!/usr/bin/env python3
"""Repeat the GF180 transient cases under WSL's native filesystem."""

import argparse
from datetime import timedelta
from pathlib import Path
import shutil

from measure_cells import CIRCUIT, SPEC, deck, model_sources, parse_trial, run_case, summarize_bracket
from measure_workload import CAMPAIGN, digest, read_json, utcnow, write_json


CAMPAIGN_ID = "open_node_gf180_native_wsl_r1"
CASE = {**next(case for case in SPEC["cases"] if case["id"] == "gf180_typical"), "id": CAMPAIGN_ID}
SECONDS = 210
INPUTS = {name: sha for name, sha in model_sources().items() if name.startswith("gf180/")}
CONTROLS = ("device_contract.json", "measure_cells.py", "ngspice_ubuntu_noble.sha256", "retry_gf180.py")


def execute(raw, pdk, ngspice):
    binary = ngspice / "usr/bin/ngspice"
    if digest(binary) != SPEC["solvers"]["ngspice"]["binary_sha256"]:
        raise ValueError("Unexpected ngspice executable")
    start = utcnow()
    deadline = start + timedelta(seconds=SECONDS)
    raw.mkdir()
    (raw / "as_executed").mkdir()
    for name in CONTROLS:
        shutil.copyfile(CAMPAIGN / name, raw / "as_executed" / name)
    for name, sha in INPUTS.items():
        source = pdk / name
        if digest(source) != sha:
            raise ValueError(f"GF180 model bytes differ for {source}")
        dest = raw / "models" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    write_json(raw / "run.json", {"started_utc": start.isoformat(), "deadline_utc": deadline.isoformat(),
                                 "sources": {name: digest(CAMPAIGN / name) for name in CONTROLS},
                                 "solver_sha256": digest(binary), "case": CASE})
    run_case(raw / CAMPAIGN_ID, CASE, ngspice, None, deadline)


def derive_retry(raw):
    receipt = read_json(raw / "run.json")
    if receipt["case"] != CASE or receipt["solver_sha256"] != SPEC["solvers"]["ngspice"]["binary_sha256"]:
        raise ValueError("Unexpected GF180 rerun receipt")
    if set(receipt["sources"]) != set(CONTROLS):
        raise ValueError("Unexpected GF180 source list")
    for name, sha in receipt["sources"].items():
        if digest(CAMPAIGN / name) != sha or digest(raw / "as_executed" / name) != sha:
            raise ValueError(f"The GF180 rerun control differs for {name}")
    for name, sha in INPUTS.items():
        if digest(raw / "models" / name) != sha:
            raise ValueError(f"The archived GF180 model differs for {name}")
    directory = raw / CAMPAIGN_ID
    observations = read_json(directory / "trials.json")
    for row in observations:
        folder = directory / row["directory"]
        expected = deck(CASE, row["bias"], row["width_ps"], row["charge_fc"], row["max_step_ps"])
        if (folder / "cell.cir").read_text(encoding="ascii") != expected:
            raise ValueError(f"GF180 circuit bytes conflict at {folder}")
        command = folder / "solver.command.json"
        if command.is_file() and read_json(command)["exit"] != row["exit"]:
            raise ValueError(f"GF180 solver status conflicts at {folder}")
        row.update(parse_trial(folder, CASE, row["exit"]))
    baselines = {row["bias"]: row["measures"] for row in observations if row["charge_fc"] == 0}
    return {"case": CASE, "trials": len(observations), "solver_sha256": receipt["solver_sha256"],
            "unsuccessful_trials": sum(row["measures"] is None for row in observations),
            "zero_pulse_measures": baselines,
            "charge_brackets": [summarize_bracket(observations, "hold", width) for width in CIRCUIT["pulse_widths_ps"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--output", type=Path)
    parser.add_argument("--pdk", type=Path)
    parser.add_argument("--ngspice", type=Path)
    args = parser.parse_args()
    if args.run:
        if not args.pdk or not args.ngspice:
            parser.error("Pass --pdk and --ngspice when executing")
        execute(args.raw.resolve(), args.pdk.resolve(), args.ngspice.resolve())
    else:
        write_json(args.output, derive_retry(args.raw))


if __name__ == "__main__":
    main()
