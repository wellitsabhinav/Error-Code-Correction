"""Algebraic and SAT qualification of generated synthesizable RTL."""

from itertools import combinations
import hashlib
from pathlib import Path

from codeforge.gf2 import rank, syndrome_from_columns, systematic_matrices
from common import BUDGET, digest, read_json, run_logged, write_json
from matrix import transform
from rtl import correction_blocks, declared, emit, ports, transform_blocks


def prove_service(code, basis):
    code.validate()
    columns = tuple(transform(column, basis) for column in code.wire_columns)
    t = [[transform(1 << j, basis) >> i & 1 for j in range(code.r)] for i in range(code.r)]
    if rank(t) != code.r:
        raise ValueError("Syndrome transformation is singular")
    if any(syndrome_from_columns(code.encode(1 << i), columns) for i in range(code.k)):
        raise ValueError("An encoder basis vector is outside the transformed nullspace")
    lookup = {syndrome: position for position, syndrome in enumerate(columns)}
    masks = (1 << i | 1 << j for i, j in combinations(range(code.n), 2))
    doubles = 0
    for mask in masks:
        syndrome = syndrome_from_columns(mask, columns)
        if not syndrome or syndrome in lookup:
            raise ValueError(f"Double-error counterexample 0x{mask:x}")
        doubles += 1
    for i in range(code.n):
        if lookup.get(syndrome_from_columns(1 << i, columns)) != i:
            raise ValueError(f"Single-error counterexample 0x{1 << i:x}")
    return {"clean_mask_count": 1, "single_mask_count": code.n, "double_mask_count": doubles,
            "argument": "For any payload, H G^T = 0, so the syndrome depends only on the fault mask."}


def linear_coefficients(path, module, operand):
    content = read_json(path)["modules"][module]
    expressions = {}
    for cell in content["cells"].values():
        if cell["type"] != "$xor":
            raise ValueError(f"Nonlinear or unsupported cell in {module}: {cell['type']}")
        connection = cell["connections"]
        if not len(connection["A"]) == len(connection["B"]) == len(connection["Y"]) == 1:
            raise ValueError(f"Unexpected XOR width in {module}")
        expressions[connection["Y"][0]] = (connection["A"][0], connection["B"][0])
    coeff = {bit: 1 << i for i, bit in enumerate(content["ports"][operand]["bits"])}
    coeff["0"] = 0

    def resolve(bit):
        if bit not in coeff:
            left, right = expressions[bit]
            coeff[bit] = resolve(left) ^ resolve(right)
        return coeff[bit]

    return [resolve(bit) for bit in content["ports"]["q"]["bits"]]


def locator_miter(candidate):
    code = candidate.code
    columns = [transform(column, candidate.basis) for column in code.columns]
    lines = [
        f"module locator_miter(input [{code.r-1}:0] syndrome, input [{code.k-1}:0] raw, output ok);",
        f"  wire [{code.k-1}:0] data; wire [2:0] flags;",
        "  p3_correct dut(syndrome, raw, data, flags);",
        f"  reg [{code.k-1}:0] flipped;",
        "  reg matched;",
        "  always @* begin",
        "    matched = 1; flipped = 0;",
        "    case (syndrome)",
    ]
    for i, column in enumerate(columns):
        effect = f"flipped[{i}] = 1;" if i < code.k else ""
        lines.append(f"      {code.r}'h{column:x}: begin {effect} end")
    lines.extend(("      default: matched = 0;", "    endcase", "  end",
                  "  assign ok = (data == (raw ^ flipped)) &&",
                  "              (flags == {syndrome != 0, matched, syndrome != 0 && !matched});", "endmodule", ""))
    return lines


def temporal_miter(candidate):
    code, latency = candidate.code, candidate.latency
    inputs, outputs = ports(candidate)
    lines = ["module temporal_miter(" + ", ".join(declared("input", n, w) for n, w in inputs.items())
             + ", output ok);"]
    lines.extend(f"  {declared('wire', name, width)};" for name, width in outputs.items())
    lines.append("  p3_codec dut(.*);")
    lines += transform_blocks(code, enc="enc_data_i", rx="dec_codeword_i", enc_word="ref_write", syn="ref_syn")
    lines += correction_blocks(code, "dec_codeword_i", "ref_syn", "ref_read", "ref_flags")
    control = {
        "ew": (1, "valid_i && write_i" if candidate.exclusive else "valid_i"),
        "er": (1, "valid_i && !write_i" if candidate.exclusive else "valid_i"),
        "eword": (code.n, "ref_write"), "edata": (code.k, "ref_read"), "eflags": (3, "ref_flags"),
    }
    for name, (width, _) in control.items():
        lines.extend(f"  {declared('reg', f'{name}_{i}', width)};" for i in range(latency + 1))
    lines.extend((f"  reg [{code.n-1}:0] echo_in, echo_out;",
                  "  reg echo_valid_in, echo_valid_out, reset_out;",
                  "  always @(posedge clk_i) begin",
                  "    reset_out <= !rst_ni;",
                  "    if (!rst_ni) begin",
                  "      echo_in <= 0; echo_out <= 0; echo_valid_in <= 0; echo_valid_out <= 0;"))
    lines.extend(f"      {name}_{i} <= 0;" for name in control for i in range(latency + 1))
    lines.extend(("    end else begin",
                  "      echo_in <= dec_codeword_i; echo_out <= echo_in;",
                  f"      echo_valid_in <= {control['er'][1]}; echo_valid_out <= echo_valid_in;"))
    for name, (_, value) in control.items():
        lines.append(f"      {name}_0 <= {value};")
        lines.extend(f"      {name}_{i} <= {name}_{i-1};" for i in range(1, latency + 1))
    flags = "{dec_detected_o, dec_corrected_o, dec_uncorrectable_o}"
    ports_or = " | ".join(f"(|{name})" for name in outputs)
    lines.extend(("    end", "  end",
                  f"  assign ok = (enc_valid_o == ew_{latency}) && (dec_valid_o == er_{latency}) &&",
                  f"      (!ew_{latency} || enc_codeword_o == eword_{latency}) &&",
                  f"      (!er_{latency} || (dec_data_o == edata_{latency} && {flags} == eflags_{latency})) &&",
                  "      (!echo_valid_out || dec_codeword_echo_o == echo_out) &&",
                  f"      (!reset_out || !({ports_or}));", "endmodule", ""))
    return lines


def verify_receipt(directory, row):
    for name, identity in row["artifact_sha256"].items():
        if digest(directory / name) != identity:
            raise ValueError(f"Conflicting qualification artifact: {name}")


def qualify(candidate, root):
    code = candidate.code
    rtl_text, _ = emit(candidate)
    rtl_sha = hashlib.sha256(rtl_text.encode("ascii")).hexdigest()
    for previous in sorted((root / "formal" / candidate.identity).glob(f"{rtl_sha[:12]}-*/record.json"),
                           key=lambda path: path.stat().st_mtime_ns):
        row = read_json(previous)
        if row["status"] == "PASS" and row["rtl_sha256"] == rtl_sha:
            verify_receipt(previous.parent, row)
            return row
    proof_sources = (Path(__file__), Path(__file__).with_name("rtl.py"), Path(__file__).with_name("matrix.py"))
    verifier_id = hashlib.sha256("".join(digest(p) for p in proof_sources).encode()).hexdigest()[:12]
    directory = root / "formal" / candidate.identity / f"{rtl_sha[:12]}-{verifier_id}"
    receipt = directory / "record.json"
    if receipt.is_file():
        saved = read_json(receipt)
        verify_receipt(directory, saved)
        return saved
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "dut.sv").write_text(rtl_text, encoding="ascii", newline="\n")
    (directory / "miters.sv").write_text("\n".join(locator_miter(candidate) + temporal_miter(candidate)),
                                         encoding="ascii", newline="\n")
    latency = candidate.latency
    commands = [
        "read_verilog -sv dut.sv",
        "prep -top p3_parity",
        "write_json parity.json",
        "design -reset",
        "read_verilog -sv dut.sv",
        "prep -top p3_syndrome",
        "write_json syndrome.json",
        "design -reset",
        "read_verilog -sv dut.sv miters.sv",
        "prep -top locator_miter -flatten",
        "memory_map",
        "opt",
        "sat -verify -prove ok 1 -show-inputs -show-outputs -dump_vcd locator-counterexample.vcd",
        "design -reset",
        "read_verilog -sv dut.sv miters.sv",
        "prep -top temporal_miter -flatten",
        f"sat -verify -seq {latency + 3} -set-at 1 rst_ni 0 -prove-skip 1 -prove ok 1 "
        "-show-inputs -show-outputs -dump_vcd reset-counterexample.vcd",
        f"sat -verify -seq {latency + 3} -prove-skip {latency + 1} -prove ok 1 "
        "-show-inputs -show-outputs -dump_vcd transaction-counterexample.vcd",
    ]
    (directory / "qualify.ys").write_text("\n".join(commands) + "\n", encoding="ascii", newline="\n")
    service = prove_service(code, candidate.basis)
    status, error = "PASS", None
    try:
        exit_code = run_logged(["yosys", "-Q", "-s", "qualify.ys"], directory / "yosys.log",
                               BUDGET["formal_timeout_seconds"], cwd=directory)
        h, _ = systematic_matrices(code.data_columns, code.r)
        expected_parity = [sum(value << bit for bit, value in enumerate(row[:code.k])) for row in h]
        expected_syndrome = [sum((transform(column, candidate.basis) >> row & 1) << bit
                                 for bit, column in enumerate(code.columns)) for row in range(code.r)]
        if exit_code != 0:
            raise ValueError("Yosys SAT failed or exceeded its time limit")
        if linear_coefficients(directory / "parity.json", "p3_parity", "data") != expected_parity:
            raise ValueError("Emitted RTL encoder coefficients differ from the independent matrix")
        if linear_coefficients(directory / "syndrome.json", "p3_syndrome", "word") != expected_syndrome:
            raise ValueError("Emitted RTL syndrome coefficients differ from the independent matrix")
        if (directory / "yosys.log").read_text(encoding="utf-8", errors="replace").count(
            "SAT proof finished - no model found: SUCCESS!"
        ) != 3:
            # Yosys uses a separate message for the combinational SAT engine.
            log = (directory / "yosys.log").read_text(encoding="utf-8", errors="replace")
            if log.count("no model found: SUCCESS!") != 3:
                raise ValueError("Missing locator or temporal SAT success in Yosys output")
    except (ValueError, KeyError) as exc:
        status, error = "FAIL", str(exc)
    result = service | {
        "status": status, "error": error, "candidate_id": candidate.identity, "code_id": code.code_id,
        "rtl_sha256": rtl_sha, "latency_cycles": latency, "echo_latency_cycles": 1,
        "initiation_interval_cycles": 1, "artifact_reference": (directory / "record.json").relative_to(root).as_posix(),
        "evidence_class": "RTL_GF2_AND_SAT_QUALIFICATION",
        "temporal_argument": "Beyond the feed-forward register horizon, no earlier state can affect an output. "
                             "SAT checks arbitrary requests, bubbles and resets across that full horizon and after reset.",
        "artifact_sha256": {path.name: digest(path) for path in directory.iterdir() if path.is_file()},
    }
    write_json(receipt, result)
    return result
