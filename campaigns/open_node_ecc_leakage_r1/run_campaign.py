#!/usr/bin/env python3
"""Run the bounded ORFS technology comparison in a new output directory."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import uuid


CAMPAIGN = Path(__file__).resolve().parent
ROOT = CAMPAIGN.parents[1]
sys.path.insert(0, str(ROOT))
from research.phase3.common import digest, guest_path, run_logged, storage, utcnow, wsl, write_json


CONTRACT = json.loads((CAMPAIGN / "contract.json").read_text(encoding="utf-8"))
FLOW = CONTRACT["flow"]
BUDGET = CONTRACT["budget"]
ARCHITECTURES = ("extended_hamming", "hsiao")
PLATFORMS = "/OpenROAD-flow-scripts/flow/platforms"
CONTROL_FILES = ("constraint.sdc", "layout.sh", "diagnostics.tcl")


def write_text(path, value):
    path.write_text(value, encoding="utf-8", newline="\n")


def source_inputs(output):
    inputs = output / "inputs"
    inputs.mkdir()
    sources = {relative for design in ARCHITECTURES for relative in CONTRACT["rtl"][design]["sources"]}
    sources.update(CONTRACT["rtl"]["common"])
    records = {}
    for relative in sorted(sources):
        source = ROOT / relative
        target = inputs / relative
        # These are inherited sources, bound to their predeclared revision and checkout bytes.
        revision = CONTRACT["parent_commit"]
        original = subprocess.check_output(["git", "show", f"{revision}:{relative}"], cwd=ROOT)
        if source.read_bytes().replace(b"\r\n", b"\n") != original.replace(b"\r\n", b"\n"):
            raise ValueError(f"Changed RTL input {relative}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        records[relative] = digest(target)
    for name in CONTROL_FILES:
        shutil.copyfile(CAMPAIGN / name, inputs / name)
        records[(CAMPAIGN / name).relative_to(ROOT).as_posix()] = digest(inputs / name)
    return records


def prepare_case(directory, platform, architecture, core_margin_um):
    directory.mkdir(parents=True)
    tech = CONTRACT["platform"][platform]
    design = CONTRACT["rtl"][architecture]
    base = f"{PLATFORMS}/{platform}"
    libraries = {f"{base}/{name}": sha for name, sha in tech["libraries"].items()}
    sensitivity = {f"{base}/{name}": sha for name, sha in
                   tech.get("sensitivity", {}).get("libraries", {}).items()}
    pins = {f"{base}/config.mk": tech["config_sha256"], **libraries, **sensitivity}
    write_text(directory / "library-inputs.sha256", "".join(f"{sha}  {name}\n" for name, sha in pins.items()))
    sources = [*design["sources"], *CONTRACT["rtl"]["common"]]
    lines = [
        f"export DESIGN_NAME = {design['top']}",
        f"export PLATFORM = {platform}",
        "export CORNER = TC",
        f"export TEMPERATURE = {tech['temperature_c']}C",
        f"export VOLTAGE = {tech['voltage_v']}",
        "export VERILOG_FILES = " + " ".join(f"/inputs/{name}" for name in sources),
        "export SDC_FILE = /inputs/constraint.sdc",
        "export ADDER_MAP_FILE :=",
        f"export CORE_UTILIZATION = {FLOW['core_utilization_percent']}",
        f"export CORE_MARGIN = {core_margin_um:g}",
        f"export PLACE_DENSITY = {FLOW['place_density']}",
        "export CORE_ASPECT_RATIO = 1",
        "export LIB_FILES = " + " ".join(libraries),
    ]
    write_text(directory / "config.mk", "\n".join(lines) + "\n")
    return list(libraries), list(sensitivity)


def run_case(output, platform, architecture, deadline, nonce, core_margin_um, route_timeout):
    directory = output / "runs" / platform / architecture
    libraries, sensitivity = prepare_case(directory, platform, architecture, core_margin_um)
    tech = CONTRACT["platform"][platform]
    top = CONTRACT["rtl"][architecture]["top"]
    time_scale = 1000 if tech["time_unit"] == "ps" else 1
    cap_scale = 0.001 if tech["load_unit"] == "pF" else 1
    seconds = min(route_timeout, int((deadline - utcnow()).total_seconds()) - 10)
    exit_code = None
    used = storage(output)
    if (seconds > 0 and used["retained_bytes"] < BUDGET["persistent_bytes"]
            and used["raw_drive_free_bytes"] >= BUDGET["minimum_free_bytes"]):
        memory = f"{BUDGET['job_memory_mib']}m"
        argv = wsl(
            "docker", "run", "--rm", "--pull", "never", "--network", "none", "--platform", "linux/amd64",
            "--name", f"greens-node-{nonce}-{platform}-{architecture.replace('_', '-')}",
            "--cpus", str(BUDGET["job_cores"]), "--memory", memory, "--memory-swap", memory,
            "--pids-limit", "256", "--tmpfs", "/tmp:rw,exec,nosuid,size=1g",
            "--volume", f"{guest_path(output / 'inputs')}:/inputs:ro",
            "--volume", f"{guest_path(directory)}:/run",
            "--env", f"NODE_TEMPERATURE_C={tech['temperature_c']}",
            "--env", f"NODE_VOLTAGE={tech['voltage_v']}",
            "--env", "NODE_SENSITIVITY_LIBRARIES=" + " ".join(sensitivity),
            "--entrypoint", "/usr/bin/timeout", FLOW["image"],
            "--kill-after=5s", f"{seconds}s", "/bin/bash", "/inputs/layout.sh",
            platform, top, str(FLOW["seed"]), f"{FLOW['period_ns'] * time_scale:g}",
            f"{FLOW['input_output_delay_ns'] * time_scale:g}",
            f"{FLOW['external_output_load_fF'] * cap_scale:g}", *libraries,
        )
        print(f"Running {platform} {architecture} with {seconds}s limit", flush=True)
        exit_code = run_logged(argv, directory / "layout.log", seconds + 8)
    else:
        write_text(directory / "layout.log", "Budget or minimum free storage precluded this run.\n")
    result = directory / "results" / platform / top / "base"
    logs = directory / "logs" / platform / top / "base"
    paths = [
        directory / "config.mk", directory / "library-inputs.sha256", directory / "layout.log",
        directory / "layout.command.json", directory / "diagnostics.log",
        directory / "diagnostics_ss_fixed_rc.log", logs / "5_2_route.json", logs / "6_report.json",
        *(result / name for name in FLOW["finish_targets"]),
    ]
    record = dict(platform=platform, architecture=architecture, seed=FLOW["seed"], exit_code=exit_code,
                  artifacts={path.relative_to(directory).as_posix(): digest(path) for path in paths
                             if path.is_file()})
    write_json(directory / "receipt.json", record)
    print(f"Finished {platform} {architecture} with exit {exit_code}", flush=True)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for this execution")
    parser.add_argument("--platform", choices=CONTRACT["platform"], action="append")
    parser.add_argument("--architecture", choices=ARCHITECTURES, action="append")
    parser.add_argument("--retry-of", type=Path, help="Original completed run whose deadline still applies")
    parser.add_argument("--core-margin-um", type=float, default=FLOW["core_margin_um"],
                        help="Core-to-die spacing for both implementations in this execution")
    parser.add_argument("--route-timeout-seconds", type=int, default=BUDGET["route_timeout_seconds"])
    args = parser.parse_args()
    if not math.isfinite(args.core_margin_um) or args.core_margin_um < 0:
        parser.error("Core margin must be finite and nonnegative")
    if args.route_timeout_seconds < 1:
        parser.error("Route timeout must be positive")
    output = args.output.resolve()
    platforms = list(dict.fromkeys(args.platform or CONTRACT["platform"]))
    architectures = list(dict.fromkeys(args.architecture or ARCHITECTURES))
    started = utcnow()
    deadline = started + timedelta(seconds=BUDGET["wall_seconds"])
    retry_of = None
    if args.retry_of:
        previous = args.retry_of.resolve()
        original = previous / "run_manifest.json"
        initial = json.loads(original.read_text(encoding="utf-8"))
        if not (previous / "status.json").is_file() or initial["contract_sha256"] != digest(CAMPAIGN / "contract.json"):
            parser.error("The previous run must be complete and match this contract")
        deadline = datetime.fromisoformat(initial["deadline_utc"])
        retry_of = digest(original)
        if deadline <= started:
            parser.error("The original campaign deadline has passed")
    output.mkdir(parents=True, exist_ok=False)
    source_hashes = source_inputs(output)
    preserved = output / "as_executed"
    preserved.mkdir()
    for name in ("contract.json", Path(__file__).name):
        shutil.copyfile(CAMPAIGN / name, preserved / name)
    for name in CONTROL_FILES:
        shutil.copyfile(output / "inputs" / name, preserved / name)
    manifest = dict(campaign=CONTRACT["id"], started_utc=started.isoformat(), deadline_utc=deadline.isoformat(),
                    contract_sha256=digest(CAMPAIGN / "contract.json"), runner_sha256=digest(Path(__file__)),
                    source_sha256=source_hashes, tool_image=FLOW["image"], platforms=platforms,
                    library_binding="explicit_make_command_line", retry_of=retry_of,
                    core_margin_um=args.core_margin_um, architectures=architectures,
                    requested_route_timeout_seconds=args.route_timeout_seconds)
    write_json(output / "run_manifest.json", manifest)
    nonce = uuid.uuid4().hex[:10]
    jobs = [(platform, architecture) for platform in platforms for architecture in architectures]
    with ThreadPoolExecutor(max_workers=BUDGET["workers"]) as workers:
        futures = [workers.submit(run_case, output, platform, architecture, deadline, nonce, args.core_margin_um,
                                  args.route_timeout_seconds)
                   for platform, architecture in jobs]
        rows = [future.result() for future in futures]
    write_json(output / "status.json", dict(campaign=CONTRACT["id"], finished_utc=utcnow().isoformat(), runs=rows))


if __name__ == "__main__":
    main()
