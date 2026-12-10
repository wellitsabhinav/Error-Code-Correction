#!/usr/bin/env python3
"""Prove the complete registered wrapper by cutting only the already-verified codec cores."""

import argparse
from pathlib import Path
import shutil

from layout import CAMPAIGN, CANDIDATES, HDL, LIMITS, digest, read_json, write_json
from verify_codecs import CORE, PASS, run_yosys


PORTS = {
    "hsiao": (("data", "word", "codeword", "data_out", None, "correction_applied", "detected_uncorrectable")),
    "bch78": ("data_i", "codeword_i", "codeword_o", "data_o", "err_detected_o", "err_corrected_o", "err_uncorrectable_o"),
    "polar128": ("data_i", "received_i", "encoded_o", "data_o", "detected_o", "corrected_o", "uncorrectable_o"),
}


def cutpoints(graph, name):
    top, width = (CANDIDATES[name][entry] for entry in ("top", "word_bits"))
    module = graph["modules"][top]
    encoder, decoder = CORE[name][:2]
    e_in, d_in, e_out, d_out, det, cor, unc = PORTS[name]
    roles = ((encoder, e_in, "core_enc_in", 64, "input"), (decoder, d_in, "core_dec_in", width, "input"),
             (encoder, e_out, "core_enc_out", width, "output"), (decoder, d_out, "core_dec_out", 64, "output"),
             (decoder, det, "core_detected", 1, "output"), (decoder, cor, "core_corrected", 1, "output"),
             (decoder, unc, "core_uncorrectable", 1, "output"))
    cores = {}
    for core in {encoder, decoder}:
        matches = [(instance, node) for instance, node in module["cells"].items() if node["type"] == core]
        if len(matches) != 1:
            raise ValueError(f"Expected one {core} instance in {top}")
        instance, connections = matches[0]
        cores[core] = connections
        del module["cells"][instance]
    if any(not node["type"].startswith("$") for node in module["cells"].values()):
        raise ValueError(f"Unexpected hierarchy in boundary {top}")
    for core, port, nickname, size, direction in roles:
        if port is None:
            continue
        entry = cores[core]
        bits = entry["connections"][port]
        if len(bits) != size or entry["port_directions"][port] != direction:
            raise ValueError(f"Cutpoint differs for {core}.{port}")
        exposed = "input" if direction == "output" else "output"
        module["ports"][nickname] = {"direction": exposed, "bits": bits}
        module["netnames"][nickname] = {"hide_name": 0, "bits": bits, "attributes": {}}
    return {"creator": graph["creator"], "modules": {"boundary_under_test": module}}


def miter(name):
    width = CANDIDATES[name]["word_bits"]
    own_detected = name != "hsiao"
    detected_port = ", core_detected" if own_detected else ""
    detected_value = "core_detected" if own_detected else "(core_corrected | core_uncorrectable)"
    return f"""module formal_boundary(input clk_i, rst_ni, valid_i, input [63:0] enc_data_i,
  input [{width - 1}:0] dec_codeword_i, core_enc_out, input [63:0] core_dec_out,
  input core_corrected, core_uncorrectable{detected_port}, output ok);
  wire enc_valid_o, dec_valid_o, dec_detected_o, dec_corrected_o, dec_uncorrectable_o;
  wire [63:0] dec_data_o, core_enc_in;
  wire [{width - 1}:0] enc_codeword_o, dec_codeword_echo_o, core_dec_in;
  boundary_under_test dut (.*);
  reg v_in, v_out;
  reg [63:0] payload_in, payload_out;
  reg [{width - 1}:0] word_in, word_echo, word_out;
  reg [2:0] status_out;
  always @(posedge clk_i) begin
    v_in <= rst_ni && valid_i;
    v_out <= rst_ni && v_in;
    payload_in <= rst_ni ? enc_data_i : 0;
    word_in <= rst_ni ? dec_codeword_i : 0;
    word_echo <= rst_ni ? word_in : 0;
    word_out <= rst_ni ? core_enc_out : 0;
    payload_out <= rst_ni ? core_dec_out : 0;
    status_out <= rst_ni ? {{{detected_value}, core_corrected, core_uncorrectable}} : 0;
  end
  assign ok = ({{enc_valid_o, dec_valid_o}} == {{2{{v_out}}}}) &&
              (core_enc_in == payload_in) && (core_dec_in == word_in) &&
              (dec_codeword_echo_o == word_echo) && (enc_codeword_o == word_out) &&
              (dec_data_o == payload_out) &&
              ({{dec_detected_o, dec_corrected_o, dec_uncorrectable_o}} == status_out);
endmodule
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    inputs, out = options.inputs.resolve(), options.output.resolve()
    source = read_json(inputs.parent / "layout_run.json")["source_sha256"]
    out.mkdir()
    shutil.copyfile(CAMPAIGN / "prove_boundary.py", out / "prove_boundary.py")
    for name, settings in CANDIDATES.items():
        if any(digest(inputs / filename) != source[filename] for filename in HDL[name]):
            raise ValueError(f"Layout source differs for {name}")
        case = out / name
        case.mkdir()
        limit = LIMITS["formal_seconds_per_claim"]
        status, _ = run_yosys(case, inputs, name, "wrapper", f"hierarchy -check -top {settings['top']}\nproc\nopt_clean\n"
                               "write_json /proof/wrapper.json", limit)
        receipt = {"status": "INCOMPLETE", "wrapper_exit": status}
        if status == 0:
            original = case / "wrapper.json"
            cut = case / "boundary_cut.json"
            write_json(cut, cutpoints(read_json(original), name))
            (case / "boundary_miter.sv").write_text(miter(name), encoding="ascii", newline="\n")
            statement = ("read_json /proof/boundary_cut.json\nread_verilog -formal -sv /proof/boundary_miter.sv\n"
                         "prep -top formal_boundary -flatten\nopt\n"
                         "sat -set-def-inputs -seq 4 -set-at 1 rst_ni 0 -prove-skip 1 -prove ok 1 -verify "
                         f"-timeout {limit - 12} -show-inputs -show-outputs -dump_vcd /proof/boundary_counterexample.vcd")
            status, log = run_yosys(case, inputs, name, "boundary", statement, limit)
            result = "PASS" if status == 0 and PASS in log else "COUNTEREXAMPLE" if "model found: FAIL" in log else "INCOMPLETE"
            receipt.update(status=result, proof_exit=status, wrapper_sha256=digest(original), cut_sha256=digest(cut),
                           log_sha256=digest(case / "boundary.log"))
        write_json(case / "receipt.json", receipt)
        print(name, receipt["status"], flush=True)


if __name__ == "__main__":
    main()
