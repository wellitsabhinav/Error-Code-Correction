#!/usr/bin/env python3
"""Repeat the GF180 finish stage and replay checked workloads in a new evidence root."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile


CAMPAIGN = Path(__file__).resolve().parent
WORKLOAD = CAMPAIGN.with_name("open_node_ecc_workload_ppas_r1")
sys.path.insert(0, str(WORKLOAD))

from measure_workload import (
    BENCH, OPERATIONS, digest, extract_case, guest_path, parent_cases, read_json, run_logged,
    time_left, utcnow, validate_simulation, verified_bytes, workload_vectors, wsl, write_json,
)


CONTRACT = read_json(CAMPAIGN / "contract.json")
FLOW = CONTRACT["flow"]
BUDGET = CONTRACT["budgets"]
PLATFORM = FLOW["platform"]
MODES = ("stock", "repaired")
CONTROLS = ("contract.json", "run_recovery.py", "gf180_nominal_rc.tcl", "finish_stage.sh",
            "replay_grid.tcl", "replay_grid.sh")


def input_identity(parent_archive):
    for path, sha in (
        (parent_archive, CONTRACT["parent"]["archive_sha256"]),
        (WORKLOAD / "contract.json", CONTRACT["parent"]["workload_contract_sha256"]),
        (WORKLOAD / "workload_results.json", CONTRACT["parent"]["workload_table_sha256"]),
    ):
        if digest(path) != sha:
            raise ValueError(f"Input SHA-256 differs at {path}")
    cohort = {row["architecture"]: row for row in parent_cases(parent_archive) if row["platform"] == PLATFORM}
    if set(cohort) != set(CONTRACT["checkpoints"]):
        raise ValueError("Unexpected GF180 parent design set")
    return cohort


def result_path(case, mode, top):
    return case / mode / "results" / PLATFORM / top / "base"


def prepare_case(case, arch, row, archive, parent_scratch):
    inherited = case / "parent"
    inherited.mkdir(parents=True)
    identity = extract_case(archive, row, inherited)
    top = identity["top"]
    attempt = f"layouts/{identity['parent_attempt']}"
    prefix = f"{attempt}/runs/{PLATFORM}/{arch}"
    status = json.loads(archive.read(f"{attempt}/status.json"))
    record, = (run for run in status["runs"] if (run["platform"], run["architecture"]) == (PLATFORM, arch))
    route = f"logs/{PLATFORM}/{top}/base/5_2_route.json"
    for source, destination in (("config.mk", "config.mk"), ("layout.log", "layout.log"), (route, "5_2_route.json")):
        (inherited / destination).write_bytes(verified_bytes(archive, f"{prefix}/{source}", record["artifacts"][source]))
    checkpoint = parent_scratch / "runs" / PLATFORM / arch / "results" / PLATFORM / top / "base"
    for mode in MODES:
        result = result_path(case, mode, top)
        result.mkdir(parents=True)
        shutil.copyfile(inherited / "config.mk", case / mode / "config.mk")
        for name, sha in CONTRACT["checkpoints"][arch].items():
            if digest(checkpoint / name) != sha:
                raise ValueError(f"Filled checkpoint SHA-256 differs at {checkpoint / name}")
            shutil.copyfile(checkpoint / name, result / name)
    checksums = "".join(f"{sha}  {name}\n" for name, sha in CONTRACT["tool_files_sha256"].items())
    (case / "tool-inputs.sha256").write_text(checksums, encoding="ascii", newline="\n")
    write_json(case / "identity.json", identity)
    return identity


def container(case, script, args, log, deadline, cap):
    seconds = time_left(deadline, cap) - 5
    if seconds < 1:
        return None
    memory = f"{BUDGET['container_memory_mib']}m"
    command = wsl("docker", "run", "--pull", "never", "--rm", "--network", "none", "--platform", "linux/amd64",
                  "--cpus", str(BUDGET["container_cores"]), "--memory", memory, "--memory-swap", memory,
                  "--pids-limit", "192", "--tmpfs", "/tmp:rw,exec,nosuid,size=512m",
                  "--volume", f"{guest_path(case)}:/case", "--volume", f"{guest_path(CAMPAIGN)}:/control:ro",
                  "--entrypoint", "/usr/bin/timeout", FLOW["image"], "--kill-after=3s", f"{seconds}s",
                  "/bin/bash", f"/control/{script}", *args)
    return run_logged(command, log, seconds + 4)


def simulate(case, identity, executables, deadline):
    arch, top = identity["architecture"], identity["top"]
    compiler = executables["iverilog"]
    backend = Path(compiler).parent.parent / "lib" / "ivl"
    relative = os.name == "nt" and (backend / "ivlpp.exe").is_file() and " " in str(backend)
    cwd = backend if relative else case
    flags = ["-B", "."] if relative else []
    executable = case / "workload.vvp"
    netlist = result_path(case, "repaired", top) / "6_final.v"
    command = [compiler, *flags, "-g2012", "-s", "tb_workload", f"-DDUT={top}", "-o", str(executable),
               str(BENCH), str(netlist), str(case / "parent" / "cell_models.v")]
    seconds = time_left(deadline, BUDGET["simulation_seconds"])
    compile_exit = run_logged(command, case / "compile.log", seconds, cwd=cwd) if seconds else None
    exits = {}
    verified = []
    for op, spec in OPERATIONS.items():
        window = case / "workloads" / op
        window.mkdir(parents=True)
        vectors = window / "vectors.txt"
        vectors.write_text("".join(workload_vectors(arch, op)), encoding="ascii", newline="\n")
        waveform = window / "activity.vcd"
        args = [f"+vectors={vectors.as_posix()}", f"+waveform={waveform.as_posix()}", f"+active={int(spec['active'])}"]
        seconds = time_left(deadline, BUDGET["simulation_seconds"])
        exits[op] = run_logged([executables["vvp"], str(executable), *args], window / "simulation.log", seconds,
                               cwd=cwd) if compile_exit == 0 and seconds else None
        if validate_simulation(window, op, exits[op]):
            verified.append(op)
    executable.unlink(missing_ok=True)
    replay_exit = container(case, "replay_grid.sh", (top, *verified), case / "replay.log", deadline,
                            BUDGET["replay_seconds"]) if verified else None
    return {"compile_exit": compile_exit, "simulation_exit": exits, "verified_workloads": verified,
            "replay_exit": replay_exit}


def execute_case(case, identity, executables, deadline):
    finish = {mode: container(case, "finish_stage.sh", (mode,), case / f"{mode}.log", deadline,
                              BUDGET["finish_seconds"]) for mode in MODES}
    measured = simulate(case, identity, executables, deadline) if finish["repaired"] == 0 else None
    write_json(case / "status.json", {"finish_exit": finish, "measurements": measured})
    print(identity["architecture"], finish, f"{len(measured['verified_workloads']) if measured else 0} checked windows",
          flush=True)


def run(parent_archive, parent_scratch, output, retry_of):
    executables = {name: shutil.which(name) for name in ("iverilog", "vvp")}
    if not all(executables.values()):
        raise ValueError("Icarus compiler and runtime are required")
    cohort = input_identity(parent_archive)
    start = utcnow()
    deadline = start + timedelta(seconds=BUDGET["campaign_seconds"])
    previous = None
    if retry_of is not None:
        prior = read_json(retry_of / "run.json")
        if prior["campaign"] != CONTRACT["id"] or prior["source_sha256"]["contract.json"] != digest(CAMPAIGN / "contract.json"):
            raise ValueError("Recovery retry has a different experiment contract")
        deadline = datetime.fromisoformat(prior["deadline_utc"])
        previous = {"attempt": retry_of.name, "receipt_sha256": digest(retry_of / "run.json")}
    if utcnow() >= deadline:
        raise ValueError("The original campaign deadline has expired")
    output.mkdir(parents=True)
    as_executed = output / "as_executed"
    as_executed.mkdir()
    for name in CONTROLS:
        shutil.copyfile(CAMPAIGN / name, as_executed / name)
    shutil.copyfile(BENCH, as_executed / BENCH.name)
    version = subprocess.run([executables["iverilog"], "-V"], capture_output=True, timeout=10, check=False)
    write_json(output / "run.json", {
        "campaign": CONTRACT["id"], "started_utc": start.isoformat(), "deadline_utc": deadline.isoformat(), "retry_of": previous,
        "source_sha256": {name: digest(as_executed / name) for name in (*CONTROLS, BENCH.name)},
        "simulator_sha256": {name: digest(Path(path)) for name, path in executables.items()},
        "simulator": version.stdout.decode(errors="replace").splitlines()[0],
    })
    cases = []
    with zipfile.ZipFile(parent_archive) as archive:
        for arch, row in cohort.items():
            case = output / arch
            cases.append((case, prepare_case(case, arch, row, archive, parent_scratch)))
    with ThreadPoolExecutor(max_workers=BUDGET["workers"]) as pool:
        futures = [pool.submit(execute_case, case, identity, executables, deadline) for case, identity in cases]
        for future in futures:
            future.result()
    write_json(output / "finished.json", {"finished_utc": utcnow().isoformat()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent_archive", type=Path)
    parser.add_argument("parent_scratch", type=Path, help="Prior raw directory containing the two filled checkpoints")
    parser.add_argument("output", type=Path, help="New directory for this execution")
    parser.add_argument("--retry-of", type=Path, help="Earlier attempt with the same hard deadline")
    args = parser.parse_args()
    run(args.parent_archive.resolve(), args.parent_scratch.resolve(), args.output.resolve(), args.retry_of)


if __name__ == "__main__":
    main()
