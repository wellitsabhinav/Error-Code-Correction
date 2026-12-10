#!/usr/bin/env python3
"""Replay the admitted parent routes under a fixed registered SECDED workload."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile


CAMPAIGN = Path(__file__).resolve().parent
ROOT = CAMPAIGN.parents[1]
PARENT = CAMPAIGN.with_name("open_node_ecc_leakage_r1")
sys.path[:0] = [str(ROOT), str(PARENT)]

from replay_routes import held_window_ps
from verify_service import reference_word
from research.phase3.common import digest, guest_path, read_json, run_logged, utcnow, wsl, write_json


CONTRACT = read_json(CAMPAIGN / "contract.json")
EXECUTION = CONTRACT["execution"]
OPERATIONS = CONTRACT["operations"]
PARENT_CONTRACT = read_json(PARENT / "contract.json")
LAYOUT_FILES = PARENT_CONTRACT["flow"]["finish_targets"]
BENCH = CAMPAIGN / "tb_workload.sv"
CONTROLS = ("contract.json", "measure_workload.py", "tb_workload.sv", "workload.sh", "workload.tcl")
WINDOW_NS = EXECUTION["window_cycles"] * EXECUTION["clock_period_ns"]


def parent_cases(archive):
    expected = CONTRACT["parent"]
    for path, checksum in (
        (archive, expected["archive_sha256"]),
        (PARENT / "results.json", expected["table_sha256"]),
        (PARENT / "contract.json", expected["contract_sha256"]),
    ):
        if digest(path) != checksum:
            raise ValueError(f"Parent hash mismatch at {path}")
    table = read_json(PARENT / "results.json")
    cases = [row for row in table["layout_attempts"]
             if row["signal_route_clean"] and row["setup_timing_pass"] and row["hold_timing_pass"]
             and len(row["held"]) == 2 and all(state["verification"] == "PASS" for state in row["held"])]
    keys = [(row["platform"], row["architecture"]) for row in cases]
    expected_keys = {(platform, architecture) for platform in PARENT_CONTRACT["platform"]
                     for architecture, rtl in PARENT_CONTRACT["rtl"].items() if "top" in rtl}
    if len(keys) != len(expected_keys) or set(keys) != expected_keys:
        raise ValueError("The matched parent routes do not form the declared platform/design pairs")
    return cases


def verified_bytes(archive, name, checksum):
    data = archive.read(name)
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError(f"Parent entry hash mismatch at {name}")
    return data


def extract_case(archive, row, case):
    platform, architecture, attempt = row["platform"], row["architecture"], row["attempt"]
    top = PARENT_CONTRACT["rtl"][architecture]["top"]
    layout = f"layouts/{attempt}"
    status = json.loads(archive.read(f"{layout}/status.json"))["runs"]
    record, = (run for run in status if (run["platform"], run["architecture"]) == (platform, architecture))
    relative = f"results/{platform}/{top}/base"
    entries = {name: record["artifacts"][f"{relative}/{name}"] for name in LAYOUT_FILES}
    for name, checksum in entries.items():
        key = f"{layout}/runs/{platform}/{architecture}/{relative}/{name}"
        (case / name).write_bytes(verified_bytes(archive, key, checksum))
    suffix = f"/{attempt}/{platform}/{architecture}/held_0/receipt.json"
    replay, = (name.removesuffix("/held_0/receipt.json") for name in archive.namelist()
               if name.startswith("replays/") and name.endswith(suffix))
    receipts = [json.loads(archive.read(f"{replay}/held_{state}/receipt.json")) for state in (0, 1)]
    input_hashes = receipts[0]["simulation_inputs_sha256"]
    if any(r["status"] != "PASS" or r["simulation_inputs_sha256"] != input_hashes for r in receipts):
        raise ValueError(f"Unqualified parent cell models in {case}")
    if input_hashes["6_final.v"] != entries["6_final.v"]:
        raise ValueError(f"Parent model and extracted netlist do not match in {case}")
    entries["cell_models.v"] = input_hashes["cell_models.v"]
    (case / "cell_models.v").write_bytes(verified_bytes(archive, f"{replay}/cell_models.v", entries["cell_models.v"]))
    return {"platform": platform, "architecture": architecture, "parent_attempt": attempt, "top": top,
            "route_markers": row["route_markers"], "full_flow_exit": row["full_flow_exit"],
            "power_grid_solver_failed": row["power_grid_solver_failed"], "stdcell_area_um2": row["stdcell_area_um2"],
            "seed": row["seed"], "inputs_sha256": entries}


@lru_cache(maxsize=None)
def codeword(architecture, payload):
    return reference_word(architecture, payload)


def workload_vectors(architecture, operation):
    spec = OPERATIONS[operation]
    for index in range(EXECUTION["window_cycles"]):
        block = f"{EXECUTION['stimulus_seed']}:{index}".encode("ascii")
        payload = int.from_bytes(hashlib.sha256(block).digest()[:8], "big")
        encoder = payload if spec["channel"] == "encoder" else 0
        decoder = payload if spec["channel"] == "decoder" else 0
        if not spec["active"]:
            encoder = decoder = int(spec.get("payload_hex", "0"), 16)
        w = spec["weight"]
        first = index % 72
        second = (first + 1 + (index * 17) % 71) % 72
        mask = ((1 << first) if w >= 1 else 0) | ((1 << second) if w == 2 else 0)
        expected = codeword(architecture, encoder)
        word = codeword(architecture, decoder) ^ mask
        yield f"{encoder:016x} {expected:018x} {word:018x} {decoder:016x} {w}\n"


def time_left(deadline, cap):
    return max(0, min(cap, int((deadline - utcnow()).total_seconds())))


def corners(platform):
    nominal = PARENT_CONTRACT["platform"][platform]
    yield "nominal", nominal
    if platform == "asap7":
        yield "ss_fixed_tt_rc", nominal["sensitivity"]


def validate_simulation(directory, operation, exit_code):
    count = EXECUTION["window_cycles"] if OPERATIONS[operation]["active"] else 0
    expected = f"GREENS_WINDOW_PASS admitted={count} completed={count} window_ns={WINDOW_NS}"
    waveform = directory / "activity.vcd"
    log = directory / "simulation.log"
    if (exit_code != 0 or not waveform.is_file() or not log.is_file()
            or expected not in log.read_text(encoding="utf-8", errors="replace").splitlines()
            or held_window_ps(waveform) != WINDOW_NS * 1000):
        return None
    return {"admitted": count, "completed": count, "window_ns": WINDOW_NS, "vcd_sha256": digest(waveform)}


def replay(case, platform, corner, library_spec, operations, deadline):
    dest = case / corner
    dest.mkdir()
    libraries = {f"platforms/{platform}/{path}": value for path, value in library_spec["libraries"].items()}
    (dest / "libraries.sha256").write_text("".join(f"{sha}  {name}\n" for name, sha in libraries.items()),
                                          encoding="ascii", newline="\n")
    limit = time_left(deadline, EXECUTION["max_case_seconds"]) - 6
    if not operations or limit < 1:
        return None
    memory = f"{EXECUTION['container_memory_mib']}m"
    command = wsl("docker", "run", "--rm", "--pull", "never", "--network", "none",
                  "--cpus", "1", "--memory", memory, "--memory-swap", memory, "--pids-limit", "192",
                  "--tmpfs", "/tmp:rw,exec,nosuid,size=512m", "--volume", f"{guest_path(case)}:/case",
                  "--volume", f"{guest_path(CAMPAIGN)}:/control:ro", "--entrypoint", "/usr/bin/timeout",
                  EXECUTION["image"], "--kill-after=4s", f"{limit}s", "/bin/bash",
                  "/control/workload.sh", corner, *operations)
    return run_logged(command, dest / "replay.log", limit + 5)


def measure(case, identity, tools, absolute_deadline):
    deadline = min(absolute_deadline, utcnow() + timedelta(seconds=EXECUTION["max_case_seconds"]))
    compiler = tools["iverilog"]
    backend = Path(compiler).parent.parent / "lib" / "ivl"
    relative = os.name == "nt" and (backend / "ivlpp.exe").is_file() and " " in str(backend)
    runtime = backend if relative else case
    executable = case / "workload.vvp"
    compile_flags = ["-B", "."] if relative else []
    command = [compiler, *compile_flags, "-g2012", "-s", "tb_workload", f"-DDUT={identity['top']}",
               "-o", str(executable), str(BENCH), str(case / "6_final.v"), str(case / "cell_models.v")]
    compile_exit = run_logged(command, case / "compile.log", time_left(deadline, 35), cwd=runtime)
    checked = []
    outcomes = {}
    for operation, spec in OPERATIONS.items():
        window = case / operation
        window.mkdir()
        vectors = window / "vectors.txt"
        vectors.write_text("".join(workload_vectors(identity["architecture"], operation)), encoding="ascii", newline="\n")
        simulation_exit = None
        if compile_exit == 0 and time_left(deadline, 40):
            command = [tools["vvp"], str(executable), f"+vectors={vectors.as_posix()}",
                       f"+waveform={(window / 'activity.vcd').as_posix()}", f"+active={int(spec['active'])}"]
            simulation_exit = run_logged(command, window / "simulation.log", time_left(deadline, 40), cwd=runtime)
        outcomes[operation] = simulation_exit
        if validate_simulation(window, operation, simulation_exit):
            checked.append(operation)
    activity_exit = {name: replay(case, identity["platform"], name, library, checked, absolute_deadline)
                     for name, library in corners(identity["platform"])}
    executable.unlink(missing_ok=True)
    write_json(case / "status.json", {"compile_exit": compile_exit, "simulation_exit": outcomes,
                                      "qualified_simulations": checked, "replay_exit": activity_exit})
    print(identity["platform"], identity["architecture"], f"{len(checked)} windows", activity_exit, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent_archive", type=Path)
    parser.add_argument("output", type=Path, help="New raw evidence directory")
    args = parser.parse_args()
    tools = {name: shutil.which(name) for name in ("iverilog", "vvp")}
    if not all(tools.values()):
        parser.error("Icarus Verilog compiler and runtime are required")
    cases = parent_cases(args.parent_archive)
    started = utcnow()
    deadline = started + timedelta(seconds=EXECUTION["budget_seconds"])
    output = args.output.resolve()
    output.mkdir(parents=True)
    controls = output / "as_executed"
    controls.mkdir()
    for name in CONTROLS:
        shutil.copyfile(CAMPAIGN / name, controls / name)
    version = subprocess.run([tools["iverilog"], "-V"], capture_output=True, timeout=10, check=False)
    write_json(output / "run.json", {"started_utc": started.isoformat(), "deadline_utc": deadline.isoformat(),
                                    "control_sha256": {name: digest(controls / name) for name in CONTROLS},
                                    "parent_archive_sha256": CONTRACT["parent"]["archive_sha256"],
                                    "simulator": version.stdout.decode(errors="replace").splitlines()[0],
                                    "simulator_sha256": {name: digest(Path(path)) for name, path in tools.items()}})
    initialized = []
    with zipfile.ZipFile(args.parent_archive) as archive:
        for row in cases:
            case = output / row["platform"] / row["architecture"]
            case.mkdir(parents=True)
            identity = extract_case(archive, row, case)
            write_json(case / "identity.json", identity)
            initialized.append((case, identity))
    with ThreadPoolExecutor(max_workers=EXECUTION["workers"]) as pool:
        results = [pool.submit(measure, case, identity, tools, deadline) for case, identity in initialized]
        for result in results:
            result.result()
    write_json(output / "finished.json", {"finished_utc": utcnow().isoformat(), "cases": len(initialized)})


if __name__ == "__main__":
    main()
