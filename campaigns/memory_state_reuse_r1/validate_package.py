#!/usr/bin/env python3
"""Validate the feasibility receipt and optionally replay its read-only parent evidence."""

import argparse
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


PACKAGE = Path(__file__).resolve().parent
REPO = PACKAGE.parents[1]
RESULTS = REPO / "campaigns/phase3_joint_optimization_r1/results"
SRAM = "sram22-same-code-write-isolated-v2-seed17"
METRICS = ("effective_ecc_mm2", "operational_kg_co2e", "manufacturing_kg_co2e", "lifecycle_kg_co2e")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_hashes(root, hashes):
    for name, expected in hashes.items():
        path = root / name
        with path.open("rb") as stream:
            observed = hashlib.file_digest(stream, "sha256").hexdigest()
        require(observed == expected, f"Source hash mismatch for {path}")


def command(args, directory):
    run = subprocess.run(args, cwd=directory, capture_output=True, timeout=60)
    output = run.stdout.decode("utf-8", errors="replace")
    if run.returncode:
        raise RuntimeError(f"{args[0]} exited with {run.returncode}\n{output}"
                           f"{run.stderr.decode('utf-8', errors='replace')}")
    return output


def sequential_bits(directory, top, source_commands):
    (directory / "inspect.ys").write_text(
        f"{source_commands}\nhierarchy -check -top {top}\nproc\nflatten\nopt\ntechmap\nopt\n"
        "write_json graph.json\n",
        encoding="ascii",
    )
    command(["yosys", "-Q", "-q", "-s", "inspect.ys"], directory)
    cells = read_json(directory / "graph.json")["modules"][top]["cells"].values()
    require(not any(re.search(r"latch|^\$mem", cell["type"]) for cell in cells),
            f"Unexpected latch or behavioral memory in {top}")
    return sum(len(cell["connections"]["Q"]) for cell in cells if "dff" in cell["type"].lower())


def count_registers(raw, directory, control, retimed, macro_names, wrapper_sources):
    counts = {}
    bodies = {role: (raw / f"source/{identity}/codec.sv").read_text(encoding="ascii")
              for role, identity in (("control", control), ("retimed", retimed))}
    top = "module p3_codec("
    require(bodies["control"].split(top)[0] == bodies["retimed"].split(top)[0],
            "The comparator uses different combinational RTL")
    echo = "  output reg [71:0] dec_codeword_echo_o,\n"
    delimiter = "\n);\n"
    for role, rtl in bodies.items():
        require(rtl.count(echo) == 1, f"Unexpected echo declaration for {role}")
        path = directory / "codec.v"
        path.write_text(rtl, encoding="ascii")
        counts[f"{role}_with_echo"] = sequential_bits(directory, "p3_codec", "read_verilog codec.v")
        hidden_echo = rtl.replace(echo, "").replace(delimiter, delimiter + "  reg [71:0] dec_codeword_echo_o;\n", 1)
        path.write_text(hidden_echo, encoding="ascii")
        counts[f"{role}_without_echo"] = sequential_bits(directory, "p3_codec", "read_verilog codec.v")

    macro_models = " ".join(f"{name}.v" for name in macro_names)
    for label, sources in (("frozen_wrapper", wrapper_sources),
                           ("write_isolated_v2", ("p3_wrapper.sv", "sram_codec.sv"))):
        counts[label] = sequential_bits(directory, "e0_sram22_top", f"read_verilog -lib {macro_models}\n"
                                       f"read_verilog -sv {' '.join(sources)}")
    return counts


def historical_lifecycle(raw, simulate, finish_receipt, contract):
    path = raw / f"eda/{SRAM}/record.json"
    route = finish_receipt(raw, path, read_json(path))
    route.update({key: contract["service"][key] for key in ("payload_bits", "codeword_bits")})
    activity = {case: read_json(raw / f"activity/{SRAM}/{case}/record.json") for case in ("uniform", "idle")}
    carbon = simulate({SRAM: route}, {SRAM: activity})
    with (RESULTS / "lifecycle_carbon.csv").open(encoding="utf-8", newline="") as stream:
        archived = {(row["profile"], row["model"]): row for row in csv.DictReader(stream)
                    if row["physical_identity"] == SRAM and row["workload"] == "uniform"}
    lifecycle = contract["lifecycle"]
    keys = {(profile, model) for profile in lifecycle["profiles"] for model in lifecycle["manufacturing_models"]}
    require({(row["profile"], row["model"]) for row in carbon} == keys == set(archived),
            "Unexpected historical SRAM22 lifecycle scenario population")
    for row in carbon:
        key = (row["profile"], row["model"])
        require(all(row[metric] == float(archived[key][metric]) for metric in METRICS),
                f"Historical lifecycle replay differs for {key}")
    return len(carbon)


def replay(raw, receipt, contract):
    sys.path.insert(0, str(REPO / "research/phase3"))
    from carbon_eval import simulate
    from common import guest_path, wsl
    from matrix import balanced, minimum
    from power import frozen_dependencies
    from publish import finish_receipt
    from sram_integration import MACROS, ORIGINAL_RTL

    verify_hashes(raw, receipt["phase3_archive_sha256"])
    isolated = raw / "sram22/same-code-write-isolated-v2/source/rtl"
    frozen = raw / "sram22/frozen-wrapper/source"
    dependencies = frozen_dependencies(raw)
    temp_root = REPO / "tmp"
    temp_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="memory_reuse_", dir=temp_root) as temporary:
        directory = Path(temporary)
        for source in (
            *(frozen / "rtl" / name for name in ORIGINAL_RTL),
            *(frozen / "source_checkout" / name / f"{name}.v" for name in MACROS),
            isolated / "p3_wrapper.sv",
        ):
            shutil.copyfile(source, directory / source.name)
        shutil.copyfile(isolated / "codec.sv", directory / "sram_codec.sv")
        counts = count_registers(raw, directory, contract["audit"]["phase_iii_same_code_control"],
                                 contract["audit"]["phase_iii_retimed"], MACROS, ORIGINAL_RTL)
        require(counts == receipt["register_bits"], f"Unexpected sequential-bit counts: {counts}")
        test_inputs = (PACKAGE / "macro_liveness_tb.sv", directory / "p3_wrapper.sv", directory / "sram_codec.sv",
                       *(directory / f"{name}.v" for name in MACROS))
        out = guest_path(directory / "liveness.vvp")
        ivl = guest_path(dependencies["sim"].parents[1] / "lib/ivl")
        command(wsl(guest_path(dependencies["sim"]), "-B", ivl, "-g2012", "-s", "macro_liveness_tb",
                    "-o", out, *map(guest_path, test_inputs)), directory)
        witness = command(wsl(guest_path(dependencies["vvp"]), out), directory)
        require(all(line in witness.splitlines() for line in receipt["macro_model_witness"]),
                f"Unexpected SRAM22 witness output: {witness}")

    codes = (balanced(64), minimum(64))
    require([code.code_id for code in codes] == receipt["ordered_code_ids"], "Unexpected code identities")
    changed = sum(codes[0].encode(1 << bit) != codes[1].encode(1 << bit) for bit in range(64))
    require(changed == receipt["different_encoder_basis_vectors"], "Unexpected stored-word compatibility")
    count = historical_lifecycle(raw, simulate, finish_receipt, contract)
    require(count == receipt["historical_lifecycle"]["rows"], "Lifecycle row count differs from the receipt")
    print(f"REPLAY_PASS {counts} macro_model_witness=PASS ordered_code_basis_differences={changed} "
          f"historical_lifecycle_rows={count}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, metavar="PHASE3_RAW",
                        help="Re-run generic Yosys, the frozen Icarus dependency and the historical lifecycle slice")
    args = parser.parse_args()
    contract = read_json(PACKAGE / "contract.json")
    receipt = read_json(PACKAGE / "manifest.json")
    verify_hashes(REPO, receipt["repository_sha256"])
    start, deadline = (datetime.fromisoformat(contract["budget"][key]) for key in ("started_utc", "deadline_utc"))
    finished = datetime.fromisoformat(receipt["gate_completed_utc"])
    require(start <= finished <= deadline and (deadline - start).total_seconds() == 14400,
            "Feasibility gate outside the original four-hour window")
    require(receipt["parent_commit"] == contract["parent_commit"] and receipt["decision"] == "NO_GO"
            and receipt["removable_soft_decoder_register_bits"] == 0
            and receipt["physical_jobs"] == [] and all(value is None for value in receipt["comparison"].values()),
            "Unexpected gate outcome or promoted comparison")
    if args.replay:
        replay(args.replay.resolve(), receipt, contract)
    print("MEMORY_STATE_REUSE_CHECK_PASS")


if __name__ == "__main__":
    main()
