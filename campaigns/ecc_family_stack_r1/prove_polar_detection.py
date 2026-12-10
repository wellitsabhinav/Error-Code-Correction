#!/usr/bin/env python3
"""Prove that every nonzero frozen syndrome outside the single-error set is rejected."""

import argparse
from pathlib import Path
import shutil

from layout import CAMPAIGN, CANDIDATES, HDL, LIMITS, digest, read_json, write_json
from reference import code_parts
from verify_codecs import PASS, run_yosys


def miter():
    frozen = int(CANDIDATES["polar128"]["frozen_mask_hex"], 16)
    coordinates = [i for i in range(128) if frozen >> i & 1]
    ordered = ", ".join(f"u[{i}]" for i in reversed(coordinates))
    signatures = code_parts("polar128")[0]
    comparisons = "\n".join(f"  assign match_word[{j}] = residual == 64'h{column:016x};"
                            for j, column in enumerate(signatures))
    return f"""module formal_polar_detection(input [127:0] received_i, output ok);
  wire [127:0] u, match_word;
  wire detected, corrected, uncorrectable;
  family_polar_transform128 reference_inverse(.u_i(received_i), .x_o(u));
  family_polar_core dut(.data_i(64'b0), .received_i(received_i),
                        .detected_o(detected), .corrected_o(corrected), .uncorrectable_o(uncorrectable));
  wire [63:0] residual = {{{ordered}}};
{comparisons}
  assign ok = {{detected, corrected, uncorrectable}} == {{(|residual), (|match_word), ((|residual) && !(|match_word))}};
endmodule
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    opts = parser.parse_args()
    src, out = opts.inputs.resolve(), opts.output.resolve()
    prior = read_json(src.parent / "layout_run.json")["source_sha256"]
    if any(digest(src / filename) != prior[filename] for filename in HDL["polar128"]):
        raise ValueError("Polar source identity differs")
    out.mkdir()
    shutil.copyfile(CAMPAIGN / "prove_polar_detection.py", out / "prove_polar_detection.py")
    (out / "polar_flags.sv").write_text(miter(), encoding="ascii", newline="\n")
    limit = LIMITS["formal_seconds_per_claim"]
    script = ("read_verilog -formal -sv /proof/polar_flags.sv\nprep -top formal_polar_detection -flatten\nopt -full\n"
              f"sat -set-def-inputs -prove ok 1 -verify -timeout {limit - 12} -show-inputs -show-outputs "
              "-dump_vcd /proof/polar_flags_counterexample.vcd")
    code, log = run_yosys(out, src, "polar128", "polar_flags", script, limit)
    status = "PASS" if code == 0 and PASS in log else "COUNTEREXAMPLE" if "model found: FAIL" in log else "INCOMPLETE"
    write_json(out / "receipt.json", {"status": status, "tool_exit": code, "log_sha256": digest(out / "polar_flags.log")})
    print("Polar flag equivalence", status, flush=True)


if __name__ == "__main__":
    main()
