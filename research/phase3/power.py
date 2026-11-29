"""Paired propagated-input and zero-delay internal power estimates."""

import argparse
import gzip
import hashlib
from pathlib import Path
import re
import shutil
import sys
import time

from common import (CONTRACT, DEFAULT_RAW, PACKAGE, REPO, container, digest, guest_path, read_json,
                    remaining, run_logged, state, storage, storage_ok, worker_lock, write_json, wsl)
from matrix import hamming
from physical import PARENT_TOPS, results_directory, verify_parent_pair
from workload import OP_CLASSES, materialize, workload

# Reuse the Phase II streaming parser for bit-level transitions and unknowns.
sys.path.insert(0, str(REPO / "research/phase2/scripts"))
from activity_stream import parse_vcd
sys.path.pop(0)

PARENT = REPO / "research/phase2_plus"
FIXTURE = PACKAGE / "activity/scoreboard.sv"
POWER = re.compile(r"^Total\s+([-+.\deE]+)\s+([-+.\deE]+)\s+([-+.\deE]+)\s+([-+.\deE]+)", re.MULTILINE)
ANNOTATIONS = re.compile(r"^([A-Za-z_]+)\s+(\d+)\s*$", re.MULTILINE)
SCORE = re.compile(r"SCOREBOARD_PASS writes=(\d+) reads=(\d+)")


def frozen_dependencies(root):
    parent = root.parent / "phase2_plus"
    ledger = read_json(parent / "campaign.json")["jobs"]
    files = {"sim": ("B01", "icarus13/bin/iverilog"), "vvp": ("B01", "icarus13/bin/vvp"),
             "model": ("B02-ZERO", "model/functional.v")}
    results = {}
    for name, (gate, artifact) in files.items():
        receipt = next(row for row in ledger[gate]["attempts"] if artifact in row.get("artifact_sha256", {}))
        path = parent / receipt["directory"] / artifact
        if receipt["artifact_sha256"][artifact] != digest(path):
            raise ValueError(f"Frozen simulator input differs from receipt: {artifact}")
        results[name] = path
    return results


def decoded_log(path):
    return path.read_text(encoding="utf-8", errors="replace")


def signature(values, scope, exclusive, k, n):
    names = {"clk_i", "rst_ni", "valid_i", "enc_data_i", "dec_codeword_i"}
    if exclusive:
        names.add("write_i")
    ports = {}
    for signal in values["signals"]:
        for alias in signal["aliases"]:
            local = alias.removeprefix(scope + ".")
            name = local.split("[")[0]
            if name in names:
                ports[(name, signal["bit"])] = (signal["binary_transitions"], signal["durations_ps"])
    if len(ports) != k + n + 3 + exclusive:
        raise ValueError(f"Primary port activity incomplete: {scope}, only {len(ports)} bits")
    return ports


def trim_window(source, destination, start, end):
    """Rebase the qualified ps observation window and emit the exact start state."""
    with source.open(encoding="ascii") as src, destination.open("w", encoding="ascii", newline="\n") as dest:
        header = []
        for line in src:
            header.append(line)
            if line.lstrip().startswith("$enddefinitions"):
                break
        if not re.search(r"\$timescale\s+1\s*ps\s+\$end", "".join(header)):
            raise ValueError("Gate waveform does not have 1 ps resolution")
        dest.writelines(header)
        values = {}
        ready, now = False, 0
        for raw in src:
            line = raw.strip()
            if not line or line.startswith("$"):
                continue
            if line.startswith("#"):
                now = int(line[1:])
                if now > start and not ready:
                    dest.write("#0\n$dumpvars\n")
                    dest.writelines(value + "\n" for value in values.values())
                    dest.write("$end\n")
                    ready = True
                if now >= end:
                    dest.write(f"#{end - start}\n")
                    break
                if ready:
                    dest.write(f"#{now - start}\n")
            elif ready:
                dest.write(line + "\n")
            else:
                code = line.split()[-1] if line[0] in "bB" else line[1:]
                values[code] = line
        if not ready or now < end:
            raise ValueError("Gate waveform does not span the observation window")


def compress(path):
    archived = path.with_suffix(path.suffix + ".gz")
    original = digest(path)
    with path.open("rb") as src, gzip.GzipFile(filename=str(archived), mode="wb", mtime=0,
                                              compresslevel=3) as zipped:
        shutil.copyfileobj(src, zipped)
    with gzip.open(archived, "rb") as rec:
        if hashlib.file_digest(rec, "sha256").hexdigest() != original:
            raise ValueError(f"Waveform failed lossless compression check: {path.name}")
    path.unlink()
    return original


def estimate(root, raw, netlist, wave, method):
    scope = "p3_gate_tb/dut" if method == "B" else "p3_primary"
    work = raw / f"method-{method.lower()}"
    work.mkdir()
    job = hashlib.sha256(str(work).encode()).hexdigest()[:16]
    limit = min(90, int(remaining(root)) - 15)
    if limit < 15:
        raise RuntimeError("Insufficient campaign time for the paired OpenSTA import")
    cmd = container("greens-p3-pwr-" + job, limit, "/phase2-plus/zero_tool.sh", mounts=(
        (PARENT / "physical", "/phase2-plus:ro"), (netlist, "/routed:ro"), (work, "/campaign-run"),
        (wave, "/activity/window.vcd:ro"),
    ), args=(scope,))
    if run_logged(cmd, work / "opensta.log", limit + 15) != 0:
        raise ValueError(f"OpenSTA Method {method} returned an error")
    annotations = [{name: int(value) for name, value in ANNOTATIONS.findall(decoded_log(work / file))}
                   for file in ("annotation.rpt", "annotation_after_power.rpt")]
    match = POWER.search(decoded_log(work / "power.rpt"))
    if match is None or not annotations[0].get("vcd"):
        raise ValueError(f"Missing power or direct-activity report for Method {method}")
    names = ("internal_w", "switching_w", "leakage_w", "total_w")
    group_power = {}
    for line in decoded_log(work / "power.rpt").splitlines():
        items = line.split()
        if items and items[0] in {"Clock", "Sequential", "Combinational"}:
            group_power[items[0]] = dict(zip(names, (float(x) for x in items[1:5])))
    return dict(zip(names, map(float, match.groups()))) | {
        "annotation_before": annotations[0], "annotation_after": annotations[1],
        "direct_pin_fraction": annotations[0]["vcd"] / sum(annotations[0].values()),
        "direct_pins_unchanged": annotations[0]["vcd"] == annotations[1].get("vcd"),
        "power_groups": group_power,
    }


def characterize(root, code, identity, netlist, top, latency, period_ns, scenario, *, exclusive=False, count=None):
    directory = root / "activity" / identity / scenario
    receipt = directory / "record.json"
    if not storage_ok(storage(root)) or remaining(root) < 180:
        raise RuntimeError("Insufficient campaign resource reserve for a power experiment")
    dep = frozen_dependencies(root)
    hashes = {name: digest(netlist / name) for name in ("6_final.odb", "6_final.spef", "6_final.sdc", "6_final.v")}
    config = {"physical_identity": identity, "top": top, "scenario": scenario, "code_id": code.code_id,
              "latency_cycles": latency, "clock_period_ns": period_ns, "exclusive": exclusive,
              "physical_artifact_sha256": hashes, "model_sha256": digest(dep["model"]),
              "simulator_sha256": digest(dep["sim"]), "vvp_sha256": digest(dep["vvp"]),
              "simulator": "Icarus 13.0 v13_0 (existing Phase II+ build)",
              "scoreboard_sha256": digest(FIXTURE), "workload_source_sha256": digest(PACKAGE / "workload.py"),
              "requested_cycles": count or CONTRACT["workloads"]["power_trace_operations"]}
    if receipt.is_file():
        saved = read_json(receipt)
        if saved["config"] != config or any(digest(directory / name) != key
                                             for name, key in saved["artifact_sha256"].items()):
            raise ValueError(f"Conflicting power receipt: {identity}/{scenario}")
        return saved
    directory.mkdir(parents=True, exist_ok=False)
    period_ps = round(period_ns * 1000)
    rows = tuple(workload(code, scenario, config["requested_cycles"], exclusive=exclusive))
    fixture = materialize(code, rows, directory, period_ps, exclusive)
    write_json(directory / "inputs.json", config | fixture)
    settings = {
        "TOP": top, "DATA_WIDTH": code.k, "WORD_WIDTH": code.n, "CYCLES": fixture["stimulus_cycles"],
        "PERIOD_PS": period_ps, "LATENCY": latency, "EXCLUSIVE": int(exclusive),
        "WRITES": fixture["expected_writes"], "READS": fixture["expected_reads"],
    }
    tools = guest_path(dep["sim"].parents[1])
    shell = wsl("bash", guest_path(PARENT / "simulator/run_in.sh"), guest_path(directory))
    waves = directory / "gate.vcd"
    trimmed = directory / "window.vcd"
    raw_hashes, results, unknown_ps, match = {}, {}, None, None
    scoreboard, errors = None, []
    reason = None
    print(f"{identity}/{scenario} Method A/B measurement", flush=True)
    try:
        compile_cmd = shell + [tools + "/bin/iverilog", "-B", tools + "/lib/ivl", "-g2012", "-s", "p3_gate_tb",
                               *[f"-DP3_{key}={value}" for key, value in settings.items()],
                               "-o", "gates.vvp", guest_path(FIXTURE), guest_path(netlist / "6_final.v"),
                               guest_path(dep["model"])]
        if run_logged(compile_cmd, directory / "compile.log", 55) != 0:
            raise ValueError("Icarus compilation failed")
        sim_cmd = shell + [
            "timeout", "--kill-after=5s", "75s", "prlimit",
            f"--fsize={CONTRACT['workloads']['single_waveform_max_bytes']}", tools + "/bin/vvp", "gates.vvp",
        ]
        if run_logged(sim_cmd, directory / "sim.log", 88) != 0:
            raise ValueError("Icarus scoreboard failed or exceeded a bounded limit")
        matched = SCORE.search(decoded_log(directory / "sim.log"))
        if matched is None:
            raise ValueError("Useful transaction count unavailable")
        writes, reads = map(int, matched.groups())
        scoreboard = {"completed_writes": writes, "completed_reads": reads,
                      "completed_pairs": writes if not exclusive and writes == reads else None}
        start = 6 * period_ps
        duration = fixture["window_ps"]
        trim_window(waves, trimmed, start, start + duration)
        with trimmed.open(encoding="ascii") as stream:
            internal = parse_vcd(stream, 0, duration)
        primary = directory / "primary.vcd"
        with primary.open(encoding="ascii") as stream:
            primary_activity = parse_vcd(stream, 0, duration)
        match = (signature(primary_activity, "p3_primary", exclusive, code.k, code.n) ==
                 signature(internal, "p3_gate_tb.dut", exclusive, code.k, code.n))
        unknown_ps = sum(signal["durations_ps"]["x"] + signal["durations_ps"]["z"] for signal in internal["signals"])
        if not match:
            raise ValueError("Primary waveform and Icarus port signatures differ")
        for method, wave in (("B", trimmed), ("A", primary)):
            try:
                row = estimate(root, directory, netlist, wave, method)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            eligible = (row["direct_pins_unchanged"] and
                        (method == "A" or (unknown_ps == 0 and row["direct_pin_fraction"] >=
                                           CONTRACT["workloads"]["min_direct_pin_fraction"])))
            complete = writes + reads if exclusive else scoreboard["completed_pairs"]
            row.update({
                "method": method, "eligibility": "ADMITTED" if eligible else "ACTIVITY_GAP",
                "energy_pj": row["total_w"] * duration / complete if eligible and complete else None,
                "idle_w": row["total_w"] if eligible and complete == 0 else None,
                "unit": "pJ/completed memory-side codec operation" if exclusive else "pJ/completed pair",
                "evidence_class": "ZERO_DELAY_ROUTED_ESTIMATE" if method == "B" else "PROPAGATED_ROUTED_ESTIMATE",
            })
            results[method] = row
        reason = "; ".join(errors) if errors else None
    except ValueError as exc:
        reason = str(exc)
    for waveform in (waves, trimmed, directory / "primary.vcd"):
        if waveform.is_file():
            raw_hashes[waveform.name] = compress(waveform)
    result = {
        "config": config, "workload": fixture, "scoreboard": scoreboard, "primary_activity_match": match,
        "unknown_bit_time_ps": unknown_ps, "results": results, "error": reason,
        "status": results.get("B", {}).get("eligibility", "FAILED_OR_PARTIAL"),
        "raw_waveform_sha256": raw_hashes, "storage": storage(root),
        "artifact_sha256": {f.relative_to(directory).as_posix(): digest(f) for f in directory.rglob("*")
                            if f.is_file() and f.suffix != ".vvp"},
    }
    write_json(receipt, result)
    print(f"{identity}/{scenario}: {result['status']} ({reason or 'complete'})", flush=True)
    return result


def baseline(root, all_workloads=False):
    code = hamming(64)
    verify_parent_pair(root)
    for arch, top in PARENT_TOPS.items():
        parent = root.parent / "phase2_plus/A02/attempt-1" / arch
        identity = f"phase2plus-{arch}-seed17-10ns"
        netlist = results_directory(parent, top, 17)
        for name in ("uniform", "correlated", "low_hd", "idle") if all_workloads else ("uniform",):
            characterize(root, code, identity, netlist, top, 1 if arch.endswith("comb") else 3, 10, name)
    paths = [*(root / "eda").glob("replication-*/record.json"),
             *(root / "eda").glob("diagnostic-*/record.json")]
    for path in sorted(paths):
        row = read_json(path)
        if row["eligibility"] != "ADMITTED":
            continue
        spec = row["spec"]
        for filename in ("6_final.v", "6_final.sdc", "6_final.spef", "6_final.odb"):
            netlist = results_directory(path.parent, spec["top"], spec["seed"])
            relative = (netlist / filename).relative_to(path.parent).as_posix()
            if row["artifact_sha256"][relative] != digest(netlist / filename):
                raise ValueError(f"Changed replication archive: {relative}")
        characterize(root, code, spec["job"], netlist, spec["top"], 1 if spec["top"] == PARENT_TOPS["secded_comb"] else 3,
                     spec["clock_period_ns"], "uniform")


def generated(root, detail=False, group=None, watch=False):
    from campaign import architecture_controls, output_retiming, prepare
    space = prepare(root)
    controls = {candidate.identity: candidate for candidate in (*architecture_controls().values(), output_retiming())}
    all_candidates = space.candidates | controls
    target = set()
    if watch:
        plan = read_json(root / "design/frozen-route-plan.json")
        target = {f"route-{ident}-seed17-10ns" for ident in plan["route_choices"].values() if ident}
    seen = set()
    deadline = time.monotonic() + 1800
    while True:
        for path in sorted((root / "eda").glob("route-p3-*/record.json")):
            row = read_json(path)
            spec = row["spec"]
            if spec["job"] in seen or (group and spec["group"] != group):
                continue
            seen.add(spec["job"])
            if row["eligibility"] != "ADMITTED":
                continue
            candidate = all_candidates[spec["qualification"]["candidate_id"]]
            netlist = results_directory(path.parent, spec["top"], spec["seed"])
            for file in ("6_final.v", "6_final.sdc", "6_final.odb", "6_final.spef"):
                if row["artifact_sha256"][(netlist / file).relative_to(path.parent).as_posix()] != digest(netlist / file):
                    raise ValueError(f"Changed candidate route: {spec['job']} {file}")
            cases = ("uniform", "correlated", "low_hd", "idle") if detail else ("uniform",)
            if detail and candidate.exclusive:
                cases += OP_CLASSES[:-1] + ("mix_interleaved", "mix_blocked", *CONTRACT["workloads"]["held_out"])
            for name in cases:
                characterize(root, candidate.code, spec["job"], netlist, spec["top"], candidate.latency,
                             spec["clock_period_ns"], name, exclusive=candidate.exclusive)
        if not watch or target <= seen:
            return
        if time.monotonic() >= deadline or remaining(root) < 180:
            raise RuntimeError("Some frozen finalist routes remain pending")
        time.sleep(12)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--detail", action="store_true")
    parser.add_argument("--group", choices=("optimization", "architecture-control", "held-out",
                                           "supplemental-promotion", "output-retiming", "retiming-held-out"))
    parser.add_argument("--watch", action="store_true", help="Follow the frozen initial finalist plan")
    parser.add_argument("cohort", choices=("baseline", "generated"))
    opts = parser.parse_args()
    root = opts.raw.resolve()
    state(root)
    with worker_lock(root, "activity"):
        if opts.cohort == "baseline":
            baseline(root, all_workloads=opts.detail)
        else:
            generated(root, detail=opts.detail, group=opts.group, watch=opts.watch)


if __name__ == "__main__":
    main()
