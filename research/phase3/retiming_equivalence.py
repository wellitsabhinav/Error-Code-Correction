"""Prove the routed same-code retiming pair's cycle-equivalent RTL boundary."""

import argparse
from pathlib import Path

from campaign import output_retiming, prepare
from common import BUDGET, DEFAULT_RAW, digest, read_json, run_logged, worker_lock, write_json
from formal import verify_receipt
from rtl import declared, emit, ports


def prove_pair(root):
    space = prepare(root)
    left = space.candidates[space.anchors["B3"]]
    right = output_retiming()
    directory = root / "formal-retiming"
    receipt = directory / "record.json"
    if receipt.is_file():
        row = read_json(receipt)
        verify_receipt(directory, row)
        return row
    left_file = root / "source" / left.identity / "codec.sv"
    right_file = root / "source" / right.identity / "codec.sv"
    original, alternative = (p.read_text(encoding="ascii") for p in (left_file, right_file))
    if original != emit(left)[0] or alternative != emit(right)[0]:
        raise ValueError("Equivalence source differs from the generated physical RTL")
    shared, sep, altered = alternative.partition("module p3_codec(")
    if not sep or shared != original.partition(sep)[0]:
        raise ValueError("The same-code comparison changed a combinational module")

    inputs, outputs = ports(left)
    names = list(inputs)
    lines = ["module retiming_equivalence(" +
             ", ".join(declared("input", n, w) for n, w in inputs.items()) + ", output same);"]
    for prefix, top in (("ref", "p3_codec"), ("alt", "retimed_codec")):
        lines.extend(f"  {declared('wire', prefix + '_' + n, w)};" for n, w in outputs.items())
        mapping = [f".{n}({n})" for n in names] + [f".{n}({prefix}_{n})" for n in outputs]
        lines.append(f"  {top} {prefix}(" + ", ".join(mapping) + ");")
    lines += ["  assign same = " + " && ".join(f"(ref_{name} == alt_{name})" for name in outputs) + ";",
              "endmodule", ""]
    directory.mkdir()
    design = directory / "pair.sv"
    design.write_text(original + "\nmodule retimed_codec(" + altered + "\n" + "\n".join(lines),
                      encoding="ascii", newline="\n")
    script = directory / "equivalence.ys"
    script.write_text(
        "read_verilog -sv pair.sv\nprep -top retiming_equivalence -flatten\n"
        "sat -seq 4 -set-at 1 rst_ni 0 -prove-skip 1 -verify -prove same 1 -show-inputs -show-outputs "
        "-dump_vcd reset-counterexample.vcd\n"
        "sat -seq 4 -prove-skip 2 -verify -prove same 1 -show-inputs -show-outputs "
        "-dump_vcd arbitrary-history-counterexample.vcd\n",
        encoding="ascii", newline="\n",
    )
    result = run_logged(["yosys", "-Q", "-s", script.name], directory / "equivalence.log",
                        BUDGET["formal_timeout_seconds"], cwd=directory)
    success = result == 0 and (directory / "equivalence.log").read_text(encoding="utf-8").count(
        "no model found: SUCCESS!") == 2
    row = {
        "candidate_id": right.identity, "reference_candidate_id": left.identity, "code_id": right.code.code_id,
        "rtl_sha256": digest(right_file), "reference_rtl_sha256": digest(left_file),
        "status": "PASS" if success else "FAIL", "latency_alignment_cycles": 0,
        "evidence_class": "EXACT_SAME_CODE_TEMPORAL_EQUIVALENCE",
        "scope": "All output bits, arbitrary operations and arbitrary received words including outside W0-W2.",
        "artifact_reference": receipt.relative_to(root).as_posix(),
        "artifact_sha256": {file.name: digest(file) for file in directory.iterdir() if file.is_file()},
    }
    write_json(receipt, row)
    return row


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    args = cli.parse_args()
    root = args.raw.resolve()
    with worker_lock(root, "retiming-equivalence"):
        row = prove_pair(root)
    print(row["status"], row["artifact_reference"])
    if row["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
