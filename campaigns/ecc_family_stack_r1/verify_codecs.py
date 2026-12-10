#!/usr/bin/env python3
"""Run exact matrix, RTL fault-injection and bounded symbolic checks."""

import argparse
from collections import Counter
from functools import lru_cache
from pathlib import Path
import re
import shutil

from layout import (
    CAMPAIGN, CANDIDATES, FLOW, HDL, LIMITS, digest, docker, read_json, run_logged, write_json,
)
from reference import FILL_PATTERNS, code_parts, injection_vectors, prove_codes


BENCH = CAMPAIGN / "tb_stream.sv"
SAT = "/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys"
PASS = "SAT proof finished - no model found: SUCCESS!"
CORE = {
    "hsiao": ("hsiao_secded_72_64_v1_encoder", "hsiao_secded_72_64_v1_decoder",
              "hsiao_secded_72_64_v1_syndrome"),
    "bch78": ("bch_78_64_t2_v1_encoder", "bch_78_64_t2_v1_decoder", "bch_78_64_t2_v1_decoder"),
    "polar128": ("family_polar_core", "family_polar_core", "family_polar_transform128"),
}
REQUIRED_CONTROLS = ("reference.py", "verify_codecs.py", "tb_stream.sv")


def simulator(runtime):
    binary = runtime / "usr/bin"
    backend = runtime / "usr/lib/x86_64-linux-gnu/ivl"
    tools = {"iverilog": binary / "iverilog", "vvp": binary / "vvp", "backend": backend}
    if not all(path.exists() for path in tools.values()):
        raise ValueError("Incomplete Ubuntu Icarus runtime")
    return tools


def compile_bench(candidate, sources, output, tools, log):
    spec = CANDIDATES[candidate]
    command = [str(tools["iverilog"]), "-B", str(tools["backend"]), "-g2012", "-s", "tb_stream",
               f"-DDUT={spec['top']}", f"-DWORD_BITS={spec['word_bits']}", "-o", str(output),
               str(BENCH), *map(str, sources)]
    return run_logged(command, log, 55, cwd=output.parent)


def run_vectors(executable, path, tools, n, warmup, active, simulation_log, timeout, vcd=None):
    args = [str(tools["vvp"]), "-M", str(tools["backend"]), str(executable), f"+vectors={path.as_posix()}",
            f"+count={n}", f"+warmup={warmup}", f"+active={int(active)}"]
    if vcd is not None:
        args.append(f"+vcd={vcd.as_posix()}")
    return run_logged(args, simulation_log, timeout, cwd=path.parent)


def fault_check(candidate, source, target, tools):
    workload = list(injection_vectors(candidate))
    inputs = target / "injection_vectors.txt"
    inputs.write_text("".join(workload), encoding="ascii", newline="\n")
    executable = target / "rtl.vvp"
    status = compile_bench(candidate, [source / name for name in HDL[candidate]], executable,
                           tools, target / "rtl_compile.log")
    if status != 0:
        return {"passed": False, "compile_exit": status, "simulation_exit": None}
    log = target / "injection.log"
    count = len(workload)
    exit_code = run_vectors(executable, inputs, tools, count, 0, True, log, 300)
    text = log.read_text(encoding="utf-8", errors="replace")
    observed = Counter(re.findall(r"(?m)^GREENS_DIAGNOSTIC flags=(\d+) payload_equal=(\d+)$", text))
    n = CANDIDATES[candidate]["word_bits"]
    checked = len(FILL_PATTERNS) * (1 + n + n * (n - 1) // 2)
    diagnostic_count = count - checked
    tag = f"GREENS_INJECTION_PASS checked={checked} diagnostics={diagnostic_count}"
    passed = exit_code == 0 and tag in text.splitlines() and sum(observed.values()) == diagnostic_count
    executable.unlink(missing_ok=True)
    return {"passed": passed, "compile_exit": status, "simulation_exit": exit_code, "checked_masks": checked if passed else None,
            "vectors_sha256": digest(inputs), "injection_log_sha256": digest(log),
            "unsupported_responses": [{"flags": int(f), "payload_equal": bool(int(p)), "count": v}
                                      for (f, p), v in sorted(observed.items())]}


def run_yosys(directory, src, candidate, label, body, limit):
    script = directory / f"{label}.ys"
    hdr = "read_verilog -sv " + " ".join(f"/inputs/{name}" for name in HDL[candidate])
    script.write_text(f"{hdr}\n{body}\n", encoding="ascii", newline="\n")
    command = docker(FLOW["image"], limit - 4, ((src, "/inputs:ro"), (directory, "/proof")), SAT,
                     ("-Q", "-T", "-s", f"/proof/{script.name}"), memory="900m")
    log = directory / f"{label}.log"
    status = run_logged(command, log, limit + 3)
    return status, log.read_text(encoding="utf-8", errors="replace")


def linear_coefficients(path, top, operand, output):
    module = read_json(path)["modules"][top]
    ports = module["ports"]
    bits = ports[operand]["bits"]
    unit = 1 << len(bits)
    input_map = {bit: 1 << index for index, bit in enumerate(bits)}
    expressions = {cell["connections"]["Y"][0]: cell for cell in module["cells"].values()
                   if len(cell["connections"].get("Y", ())) == 1}

    def product(a, b):
        if a == 0 or b == 0 or a == (b ^ unit):
            return 0
        if a == unit or a == b:
            return b
        if b == unit:
            return a
        raise ValueError(f"Nonlinear operation in {top}.{output}")

    @lru_cache(maxsize=None)
    def resolve(bit):
        if bit == "0":
            return 0
        if bit == "1":
            return unit
        if bit in input_map:
            return input_map[bit]
        cell = expressions.get(bit)
        if cell is None:
            raise ValueError(f"Unexpected signal {bit} in {top}.{output}")
        connections = cell["connections"]
        gate = cell["type"]
        a = resolve(connections["A"][0])
        if gate == "$_NOT_":
            return a ^ unit
        b = resolve(connections["B"][0])
        if gate == "$_XOR_":
            return a ^ b
        if gate == "$_XNOR_":
            return a ^ b ^ unit
        if gate == "$_AND_":
            return product(a, b)
        if gate == "$_OR_":
            return a ^ b ^ product(a, b)
        if gate == "$_MUX_":
            return a ^ product(resolve(connections["S"][0]), a ^ b)
        raise ValueError(f"Unsupported linear-cone cell {gate} in {top}")

    return tuple(resolve(bit) for bit in ports[output]["bits"])


def transpose(rows, width):
    return tuple(sum((row >> bit & 1) << i for i, row in enumerate(rows)) for bit in range(width))


def prove_linear(candidate, src, dest):
    n = CANDIDATES[candidate]["word_bits"]
    columns, generator = code_parts(candidate)
    encoder, _, syndrome_top = CORE[candidate]
    if candidate == "polar128":
        protected = [(encoder, "data_i", "encoded_o", transpose(generator, n)),
                     (syndrome_top, "u_i", "x_o", tuple(
                         sum(1 << j for j in range(n) if (i & j) == i) for i in range(n)))]
    else:
        checks = transpose(columns, n - 64)
        if candidate == "bch78":
            # The RTL exposes the four GF(2^7) evaluations rather than the
            # independent systematic 14-bit parity-check basis.
            from green_ecc_phy.bch import BinaryExtensionField
            field = BinaryExtensionField(7, 0x83)
            positions = (*range(14, 78), *range(14))
            packed = [sum(field.pow(2, exponent * root) << (7 * (root - 1)) for root in (1, 2, 3, 4))
                      for exponent in positions]
            checks = transpose(packed, 28)
        protected = [(encoder, "data_i", "codeword_o", transpose(generator, n)),
                     (syndrome_top, "codeword_i", "syndrome_o", checks)]
    result = {}
    for top, operand, output, expected in protected:
        label = f"linear_{output}"
        graph = dest / f"{label}.json"
        script = f"hierarchy -check -top {top}\nproc\nflatten\nopt\ntechmap\nopt\nwrite_json /proof/{graph.name}"
        status, _ = run_yosys(dest, src, candidate, label, script, LIMITS["formal_seconds_per_claim"])
        result[output] = {"status": "INCOMPLETE", "tool_exit": status}
        if status == 0:
            try:
                actual = linear_coefficients(graph, top, operand, output)
            except (KeyError, ValueError) as error:
                result[output]["reason"] = str(error)
                continue
            result[output] = {"status": "PASS" if actual == expected else "MATRIX_MISMATCH", "tool_exit": status,
                              "graph_sha256": digest(graph), "output_bits": len(expected)}
    return result


def temporal_miter(candidate):
    n = CANDIDATES[candidate]["word_bits"]
    top = CANDIDATES[candidate]["top"]
    return f"""
module formal_bus(input clk_i, rst_ni, valid_i, input [63:0] enc_data_i,
                  input [{n-1}:0] dec_codeword_i, output ok);
  wire enc_valid_o, dec_valid_o, dec_detected_o, dec_corrected_o, dec_uncorrectable_o;
  wire [63:0] dec_data_o;
  wire [{n-1}:0] enc_codeword_o, dec_codeword_echo_o;
  {top} dut(.*);
  reg valid_in, valid_out, reset_out;
  reg [{n-1}:0] echo_in, echo_out;
  always @(posedge clk_i) begin
    reset_out <= !rst_ni;
    if (!rst_ni) begin
      valid_in <= 0; valid_out <= 0; echo_in <= 0; echo_out <= 0;
    end else begin
      valid_in <= valid_i; valid_out <= valid_in; echo_in <= dec_codeword_i; echo_out <= echo_in;
    end
  end
  assign ok = ({{enc_valid_o, dec_valid_o}} == {{2{{valid_out}}}}) &&
      (dec_codeword_echo_o == echo_out) &&
      (!reset_out || {{enc_codeword_o, dec_data_o, dec_detected_o, dec_corrected_o, dec_uncorrectable_o}} == 0);
endmodule
"""


def fault_miter(candidate, weight):
    n = CANDIDATES[candidate]["word_bits"]
    corrected = weight == 1 or (weight == 2 and CANDIDATES[candidate]["double_service"] == "CORRECT")
    flags = 0 if weight == 0 else 6 if corrected else 5
    output_rows = transpose(code_parts(candidate)[1], n)
    exprs = [f"  assign codeword[{i}] = ^(payload & 64'h{coeff:016x});" for i, coeff in enumerate(output_rows)]
    mask = {0: f"{n}'b0", 1: f"({n}'b1 << first)", 2: f"(({n}'b1 << first) | ({n}'b1 << second))"}
    legal = {0: "1'b1", 1: f"(first < {n})", 2: f"(first < {n} && second < {n} && first != second)"}
    decoder = CORE[candidate][1]
    mapping = (".data_i(64'b0), .received_i(received), .data_o(decoded), .detected_o(flags[2]), "
               ".corrected_o(flags[1]), .uncorrectable_o(flags[0])" if candidate == "polar128" else
               ".codeword_i(received), .data_o(decoded), .err_detected_o(flags[2]), "
               ".err_corrected_o(flags[1]), .err_uncorrectable_o(flags[0])")
    data = " && (decoded == payload)" if flags != 5 else ""
    return (f"module formal_fault(input [63:0] payload, input [6:0] first, second, output ok);\n"
            f"  wire [{n-1}:0] codeword, received; wire [63:0] decoded; wire [2:0] flags;\n"
            + "\n".join(exprs)
            + f"\n  assign received = codeword ^ {mask[weight]};\n"
            f"  {decoder} dut({mapping});\n  assign ok = !{legal[weight]} || ((flags == 3'd{flags}){data});\nendmodule\n")


def sat_check(candidate, src, dest, label, module, statement, proof):
    path = dest / f"{label}.sv"
    path.write_text(module, encoding="ascii", newline="\n")
    limit = LIMITS["formal_seconds_per_claim"]
    script = (f"read_verilog -formal -sv /proof/{path.name}\nprep -top {statement} -flatten\n"
              f"opt\nsat -set-def-inputs {proof} -prove ok 1 -verify -timeout {limit - 12} "
              f"-show-inputs -show-outputs -dump_vcd /proof/{label}_counterexample.vcd")
    status, log = run_yosys(dest, src, candidate, label, script, limit)
    outcome = "PASS" if status == 0 and PASS in log else "COUNTEREXAMPLE" if "model found: FAIL" in log else "INCOMPLETE"
    return {"status": outcome, "tool_exit": status}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, help="Verified layout source snapshot")
    parser.add_argument("runtime", type=Path, help="Ubuntu Icarus package extraction")
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", choices=CANDIDATES)
    args = parser.parse_args()
    src, output = args.inputs.resolve(), args.output.resolve()
    tools = simulator(args.runtime.resolve())
    output.mkdir(parents=True)
    for name in REQUIRED_CONTROLS:
        shutil.copyfile(CAMPAIGN / name, output / name)
    write_json(output / "model_proof.json", prove_codes())
    write_json(output / "tools.json", {name: digest(path) for name, path in tools.items() if path.is_file()})
    for name in (args.candidate,) if args.candidate else ("polar128", "hsiao", "bch78"):
        dest = output / name
        dest.mkdir()
        injection = fault_check(name, src, dest, tools)
        print(name, "RTL injection", injection["passed"], flush=True)
        linear = prove_linear(name, src, dest)
        temporal = sat_check(name, src, dest, "temporal", temporal_miter(name), "formal_bus",
                             "-seq 4 -set-at 1 rst_ni 0 -prove-skip 1")
        fault = {}
        for weight in (0, 1, 2):
            fault[str(weight)] = sat_check(name, src, dest, f"fault_w{weight}", fault_miter(name, weight),
                                           "formal_fault", "")
            print(name, f"arbitrary payload W{weight}", fault[str(weight)]["status"], flush=True)
        write_json(dest / "summary.json", {"injection": injection, "linear": linear,
                                           "four_cycle_bus_sat": temporal, "arbitrary_payload_fault_sat": fault})


if __name__ == "__main__":
    main()
