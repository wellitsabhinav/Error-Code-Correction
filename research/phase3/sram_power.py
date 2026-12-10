"""Estimate routed SRAM22 wrapper logic energy on observed memory operations."""

import argparse
from collections import Counter
import hashlib
from pathlib import Path
import random

from common import CONTRACT, DEFAULT_RAW, PACKAGE, PHYSICAL, REPO, container, digest, guest_path, read_json, run_logged
from common import remaining, state, storage, storage_ok, worker_lock, write_json, wsl
from formal import verify_receipt
from matrix import minimum
from physical import results_directory
from power import ANNOTATIONS, SCORE, compress, decoded_log, frozen_dependencies, parse_vcd, trim_window
from sram_integration import MACROS
from workload import IDLE, READ, WRITE, workload

ACTIVITY = PACKAGE / "activity"
TB = ACTIVITY / "sram_scoreboard.sv"
PERIOD_PS = 10_000
PRIMARIES = {"clk": 1, "rstb": 1, "ce": 1, "we": 1, "addr": 8, "payload_in": 64}


def fixture(raw, scenario):
    code = minimum(64)
    count = CONTRACT["workloads"]["power_trace_operations"]
    memory, lines, primary, seen = {}, [], [], Counter()
    rng = random.Random(339037)
    output = None

    def append(ce, we, addr, data):
        nonlocal output
        if ce and we:
            memory[addr] = data
        elif ce:
            output = memory[addr]
        value = (((int(ce) << 1 | int(we)) << 8 | addr) << 64 | data) << 65
        value |= 0 if output is None else (1 << 64) | output
        lines.append(f"{value:035x}\n")

    for address in range(256):
        append(True, True, address, rng.getrandbits(64))
    append(True, False, 0, 0)
    for index, row in enumerate(workload(code, scenario, count, exclusive=True)):
        op = IDLE if row.operation == IDLE else WRITE if row.operation == WRITE else READ
        seen[op] += 1
        addr = (index * 61 + (index // 16) * 13) % 256
        ce, we = op != IDLE, op == WRITE
        append(ce, we, addr, row.encoder_data)
        primary.append((1, int(ce), int(we), addr, row.encoder_data))
    vector_path = raw / "vectors.hex"
    vector_path.write_text("".join(lines), encoding="ascii", newline="\n")
    duration = count * PERIOD_PS
    with (raw / "primary.vcd").open("w", encoding="ascii", newline="\n") as handle:
        handle.write("$timescale 1ps $end\n$scope module p3_sram_primary $end\n")
        for index, (name, width) in enumerate(PRIMARIES.items()):
            handle.write(f"$var wire {width} {chr(33 + index)} {name} " +
                         (f"[{width-1}:0] " if width > 1 else "") + "$end\n")
        handle.write("$upscope $end\n$enddefinitions $end\n")
        for cycle, values in enumerate(primary):
            handle.write(f"#{cycle * PERIOD_PS}\n0!\n")
            for index, (value, width) in enumerate(zip(values, list(PRIMARIES.values())[1:]), 1):
                symbol = chr(33 + index)
                handle.write((f"{value}{symbol}" if width == 1 else f"b{value:b} {symbol}") + "\n")
            handle.write(f"#{cycle * PERIOD_PS + PERIOD_PS // 2}\n1!\n")
        handle.write(f"#{duration}\n0!\n")
    return {
        "stimulus_cycles": count, "operations": dict(seen), "window_ps": duration, "period_ps": PERIOD_PS,
        "utilization": (seen[READ] + seen[WRITE]) / count,
        "logical_workload_sha256": digest(vector_path), "expected_reads": seen[READ], "expected_writes": seen[WRITE],
        "window_start_ps": (6 + 257) * PERIOD_PS, "initialization_words": 256,
    }


def switches(data, prefix):
    result = {}
    for signal in data["signals"]:
        for alias in signal["aliases"]:
            port = alias.removeprefix(prefix + ".").split("[")[0]
            if port in PRIMARIES:
                result[port, signal["bit"]] = (signal["binary_transitions"], signal["durations_ps"])
    if len(result) != sum(PRIMARIES.values()):
        raise ValueError("Incomplete SRAM22 input activity signature")
    return result


def static_estimate(root, working, netlist, views, wave, method):
    directory = working / ("method-" + method.lower())
    directory.mkdir()
    arg = "p3_sram_tb/dut" if method == "B" else "p3_sram_primary"
    task = hashlib.sha256(str(directory).encode()).hexdigest()[:14]
    argv = container("greens-p3-macro-" + task, 85, "/phase3-activity/sram_power.sh", mounts=(
        (ACTIVITY, "/phase3-activity:ro"), (views, "/macro-views:ro"), (netlist, "/routed:ro"),
        (wave, "/activity/window.vcd:ro"), (directory, "/campaign-run"),
    ), args=(arg,))
    if run_logged(argv, directory / "opensta.log", min(100, int(remaining(root)))) != 0:
        raise ValueError("OpenSTA macro activity import failed")
    reports = [dict((kind, int(n)) for kind, n in ANNOTATIONS.findall(decoded_log(directory / name)))
               for name in ("annotation.rpt", "annotation_after_power.rpt")]
    power = {}
    keys = ("internal_w", "switching_w", "leakage_w", "total_w")
    for line in decoded_log(directory / "power.rpt").splitlines():
        items = line.split()
        if items and items[0] in ("Sequential", "Combinational", "Clock"):
            power[items[0]] = dict(zip(keys, map(float, items[1:5])))
    if len(power) != 3 or reports[0].get("vcd", 0) == 0:
        raise ValueError("Missing ECC logic group or input annotation report")
    return {key: sum(group[key] for group in power.values()) for key in keys} | {
        "annotation_before": reports[0], "annotation_after": reports[1], "power_groups": power,
        "direct_pin_fraction": reports[0]["vcd"] / sum(reports[0].values()),
        "direct_pins_unchanged": reports[0]["vcd"] == reports[1].get("vcd"),
    }


def measure(root, physical, scenario):
    route = read_json(physical)
    if route["eligibility"] != "ADMITTED":
        return
    verify_receipt(physical.parent, route)
    identity = route["spec"]["job"]
    target = root / "activity" / identity / scenario
    reference = target / "record.json"
    if reference.is_file():
        verify_receipt(target, read_json(reference))
        return
    if not storage_ok(storage(root)) or remaining(root) < 180:
        raise RuntimeError("Resource reserve crossed before macro power")
    target.mkdir(parents=True, exist_ok=False)
    data = fixture(target, scenario)
    netlist = results_directory(physical.parent, route["spec"]["top"], route["spec"]["seed"])
    source = root / "sram22" / identity.removeprefix("sram22-").removesuffix("-seed17") / "source/source_checkout"
    models = [source / macro / (macro + ".v") for macro in MACROS]
    dependencies = frozen_dependencies(root)
    inputs = {
        "physical_identity": identity, "scenario": scenario, "code_id": minimum(64).code_id,
        "clock_period_ns": 10.0, "latency_cycles": 1, "exclusive": True, "macro_capacity_words": 256,
        "physical_artifact_sha256": {name: digest(netlist / name) for name in PHYSICAL["required_route_artifacts"]},
        "macro_model_sha256": {path.name: digest(path) for path in models}, "scoreboard_sha256": digest(TB),
    }
    write_json(target / "inputs.json", inputs | data)
    recorded, results, unknown, matched, problem = None, {}, None, None, None
    try:
        simulator = guest_path(dependencies["sim"].parents[1])
        shell = wsl("bash", guest_path(REPO / "research/phase2_plus/simulator/run_in.sh"), guest_path(target))
        command = shell + [simulator + "/bin/iverilog", "-B", simulator + "/lib/ivl", "-g2012", "-s", "p3_sram_tb",
                           f"-DP3_CYCLES={data['stimulus_cycles']}", f"-DP3_WRITES={data['expected_writes']}",
                           f"-DP3_READS={data['expected_reads']}", "-o", "gate.vvp", guest_path(TB),
                           *map(guest_path, models), guest_path(dependencies["model"]), guest_path(netlist / "6_final.v")]
        if run_logged(command, target / "compile.log", 55) != 0:
            raise ValueError("SRAM22 mapped netlist failed compilation")
        if run_logged(shell + ["timeout", "--kill-after=5s", "75s", "prlimit", "--fsize=268435456",
                               simulator + "/bin/vvp", "gate.vvp"], target / "sim.log", 88) != 0:
            raise ValueError("SRAM22 mapped scoreboard failed")
        match = SCORE.search(decoded_log(target / "sim.log"))
        writes, reads = map(int, match.groups()) if match else (None, None)
        if (writes, reads) != (data["expected_writes"], data["expected_reads"]):
            raise ValueError("Incorrect useful operation count")
        recorded = {"completed_writes": writes, "completed_reads": reads, "completed_pairs": None}
        start, duration = data["window_start_ps"], data["window_ps"]
        trimmed, primary = target / "window.vcd", target / "primary.vcd"
        trim_window(target / "gate.vcd", trimmed, start, start + duration)
        with trimmed.open(encoding="ascii") as handle:
            values = parse_vcd(handle, 0, duration)
        with primary.open(encoding="ascii") as handle:
            expected = parse_vcd(handle, 0, duration)
        matched = switches(values, "p3_sram_tb.dut") == switches(expected, "p3_sram_primary")
        unknown = sum(s["durations_ps"]["x"] + s["durations_ps"]["z"] for s in values["signals"])
        if not matched:
            raise ValueError("SRAM22 waveform input mismatch")
        for method, wave in (("B", trimmed), ("A", primary)):
            result = static_estimate(root, target, netlist, source, wave, method)
            eligible = (result["direct_pins_unchanged"] and (method == "A" or (unknown == 0 and
                        result["direct_pin_fraction"] >= CONTRACT["workloads"]["min_direct_pin_fraction"])))
            count = writes + reads
            results[method] = result | {
                "method": method, "eligibility": "ADMITTED" if eligible else "ACTIVITY_GAP",
                "energy_pj": result["total_w"] * duration / count if count and eligible else None,
                "idle_w": result["total_w"] if not count and eligible else None,
                "unit": "pJ/completed SRAM22 operation, ECC logic groups",
                "evidence_class": "SRAM22_LOGIC_ONLY_ZERO_DELAY" if method == "B" else "SRAM22_LOGIC_ONLY_PROPAGATED",
            }
    except ValueError as exc:
        problem = str(exc)
    wave_hashes = {name: compress(target / name) for name in ("gate.vcd", "window.vcd", "primary.vcd")
                   if (target / name).is_file()}
    result = {"config": inputs, "workload": data, "scoreboard": recorded, "primary_activity_match": matched,
              "unknown_bit_time_ps": unknown, "error": problem, "results": results, "storage": storage(root),
              "status": results.get("B", {}).get("eligibility", "FAILED_OR_PARTIAL"), "raw_waveform_sha256": wave_hashes,
              "artifact_sha256": {file.relative_to(target).as_posix(): digest(file) for file in target.rglob("*")
                                  if file.is_file() and file.suffix != ".vvp"}}
    write_json(reference, result)
    print(f"{identity}/{scenario}: {result['status']} {problem or ''}", flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    args = cli.parse_args()
    root = args.raw.resolve()
    state(root)
    with worker_lock(root, "activity"):
        for physical in sorted((root / "eda").glob("sram22-*/record.json")):
            for scenario in ("read_clean", "write_clean", "idle", "uniform", *CONTRACT["workloads"]["held_out"]):
                measure(root, physical, scenario)


if __name__ == "__main__":
    main()
