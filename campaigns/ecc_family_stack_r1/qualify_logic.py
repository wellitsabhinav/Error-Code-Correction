#!/usr/bin/env python3
"""Qualify the elaborated decoder for every payload and each admitted error mask."""

import argparse
from collections import Counter
from functools import lru_cache
from pathlib import Path
import shutil

from layout import CAMPAIGN, CANDIDATES, HDL, LIMITS, digest, read_json, write_json
from reference import code_parts, injection_vectors, masks, prove_codes
from verify_codecs import CORE, PASS, linear_coefficients, prove_linear, run_yosys, temporal_miter, transpose


def bit_profiles(rows, width):
    """Transpose a matrix to integer bitsets, one per input or output wire."""
    columns = [bytearray((len(rows) + 7) // 8) for _ in range(width)]
    for i, row in enumerate(rows):
        while row:
            bit = row & -row
            columns[bit.bit_length() - 1][i // 8] |= 1 << (i % 8)
            row ^= bit
    return tuple(int.from_bytes(column, "little") for column in columns)


def decoder_outputs(graph, name, received, domain):
    """Propagate payload coefficients, constant bitsets, and unknown masks.

    Each constant bit is an independent fault instance. A non-affine gate is
    an unresolved proof, even if every finite test vector would pass it.
    """
    module = read_json(graph)["modules"][CORE[name][1]]
    ports = module["ports"]
    word_port, data_port, flag_ports = {
        "hsiao": ("word", "data_out", ("detected_uncorrectable", "correction_applied")),
        "bch78": ("codeword_i", "data_o", ("err_uncorrectable_o", "err_corrected_o", "err_detected_o")),
        "polar128": ("received_i", "data_o", ("uncorrectable_o", "corrected_o", "detected_o")),
    }[name]
    inputs = dict(zip(ports[word_port]["bits"], received, strict=True))
    if name == "polar128":
        inputs.update(dict.fromkeys(ports["data_i"]["bits"], (0, 0, 0)))
    drivers = {cell["connections"]["Y"][0]: cell for cell in module["cells"].values()
               if len(cell["connections"].get("Y", ())) == 1}

    def xor(a, b):
        unknown = a[2] | b[2]
        return a[0] ^ b[0], (a[1] ^ b[1]) & ~unknown, unknown

    def invert(a):
        return a[0], (a[1] ^ domain) & ~a[2], a[2]

    def conjunction(a, b):
        if not a[0] and not b[0]:
            unknown = (a[2] & (b[1] | b[2])) | (b[2] & (a[1] | a[2]))
            return 0, a[1] & b[1], unknown
        if a == (0, 0, 0) or b == (0, 0, 0):
            return 0, 0, 0
        if a == invert(b):
            return 0, 0, a[2] | b[2]
        if a == (0, domain, 0) or a == b:
            return b
        if b == (0, domain, 0):
            return a
        raise ValueError("Gate product is outside the common affine representation over payloads")

    def mux(a, b, select):
        if select[0]:
            return xor(a, conjunction(select, xor(a, b)))
        b_selected = select[1]
        a_selected = domain & ~(b_selected | select[2])
        agreed = select[2] & ~(a[2] | b[2] | (a[1] ^ b[1])) if a[0] == b[0] else 0
        a_known, b_known = (a_selected & ~a[2]) | agreed, b_selected & ~b[2]
        if a_known and b_known and a[0] != b[0]:
            raise ValueError("Multiplexer requires different affine coefficients across fault masks")
        coefficient = b[0] if b_known else a[0] if a_known else 0
        return coefficient, (a[1] & a_known) | (b[1] & b_known), domain & ~(a_known | b_known)

    @lru_cache(maxsize=None)
    def resolve(bit):
        if bit in ("0", "1", "x", "z"):
            return 0, domain if bit == "1" else 0, domain if bit in ("x", "z") else 0
        if bit in inputs:
            return inputs[bit]
        if bit not in drivers:
            raise ValueError(f"Unknown, undriven, or nonbinary decoder wire {bit}")
        cell = drivers[bit]
        gate, variables = cell["type"], cell["connections"]
        if gate not in ("$_NOT_", "$_BUF_", "$_XOR_", "$_XNOR_", "$_AND_", "$_NAND_",
                        "$_OR_", "$_NOR_", "$_MUX_"):
            raise ValueError(f"Unsupported decoder gate {gate} at wire {bit}")
        a = resolve(variables["A"][0])
        if gate in ("$_NOT_", "$_BUF_"):
            return invert(a) if gate == "$_NOT_" else a
        b = resolve(variables["B"][0])
        if gate in ("$_XOR_", "$_XNOR_"):
            c = xor(a, b)
        elif gate in ("$_AND_", "$_NAND_"):
            c = conjunction(a, b)
        elif gate in ("$_OR_", "$_NOR_"):
            c = invert(conjunction(invert(a), invert(b)))
        else:
            c = mux(a, b, resolve(variables["S"][0]))
        return invert(c) if gate in ("$_XNOR_", "$_NAND_", "$_NOR_") else c

    data = tuple(resolve(bit) for bit in ports[data_port]["bits"])
    flags = tuple(resolve(ports[flag]["bits"][0]) for flag in flag_ports)
    if name == "hsiao":
        uncorrectable, corrected = flags
        # The registered Hsiao boundary reports the OR of its two core flags.
        flags += (invert(conjunction(invert(uncorrectable), invert(corrected))),)
    return data, flags


def prove_fault_service(graph, name):
    spec = CANDIDATES[name]
    width = spec["word_bits"]
    buckets = [tuple(masks(width, weight)) for weight in range(3)]
    domains = []
    start = 0
    for bucket in buckets:
        domains.append(((1 << len(bucket)) - 1) << start)
        start += len(bucket)
    domain = (1 << start) - 1
    profiles = bit_profiles(sum(buckets, ()), width)
    coefficients = transpose(code_parts(name)[1], width)
    data, flags = decoder_outputs(graph, name, tuple((c, p, 0) for c, p in zip(coefficients, profiles, strict=True)), domain)
    result = {}
    for weight, scope in enumerate(domains):
        service = 0 if weight == 0 else 5 if weight == 2 and spec["double_service"] == "DETECT" else 6
        flag_ok = all(coef == 0 and not (unknown & scope) and (bias & scope) == (scope if (service >> i) & 1 else 0)
                      for i, (coef, bias, unknown) in enumerate(flags))
        data_ok = service == 5 or all(coef == 1 << i and not ((bias | unknown) & scope)
                                      for i, (coef, bias, unknown) in enumerate(data))
        result[str(weight)] = {"status": "PASS" if flag_ok and data_ok else "MISMATCH",
                               "mask_count": scope.bit_count(), "symbolic_payload_bits": 64,
                               "flags": service, "payload_required": service != 5}
    return result


def inject(graph, name, vectors):
    width = CANDIDATES[name]["word_bits"]
    records = [tuple(int(item, 16) for item in line.split()) for line in vectors]
    domain = (1 << len(records)) - 1
    word, expected, reference_flags, checked = zip(*(row[2:] for row in records), strict=True)
    data, flags = decoder_outputs(graph, name, tuple((0, value, 0) for value in bit_profiles(word, width)), domain)
    data_diff = data_unknown = 0
    for (_, actual, unknown), reference in zip(data, bit_profiles(expected, 64), strict=True):
        data_diff |= actual ^ reference
        data_unknown |= unknown
    flag_diff = flag_unknown = 0
    for (_, actual, unknown), reference in zip(flags, bit_profiles(reference_flags, 3), strict=True):
        flag_diff |= actual ^ reference
        flag_unknown |= unknown
    checked_mask, = bit_profiles(checked, 1)
    data_mask, = bit_profiles([int(flag != 5) for flag in reference_flags], 1)
    diagnostics = Counter()
    byte_count = (len(records) + 7) // 8
    profile = [bias.to_bytes(byte_count, "little") for _, bias, _ in flags]
    wrong = data_diff.to_bytes(byte_count, "little")
    unknown = (flag_unknown | data_unknown).to_bytes(byte_count, "little")
    for i, is_checked in enumerate(checked):
        if not is_checked:
            if not ((unknown[i // 8] >> (i % 8)) & 1):
                observed = sum(((bits[i // 8] >> (i % 8)) & 1) << j for j, bits in enumerate(profile))
                diagnostics[(observed, not ((wrong[i // 8] >> (i % 8)) & 1))] += 1
    failed = ((flag_diff | flag_unknown | ((data_diff | data_unknown) & data_mask)) & checked_mask).bit_count()
    return {"status": "PASS" if not failed else "MISMATCH", "checked": checked_mask.bit_count(), "failures": failed,
            "indeterminate_diagnostics": ((flag_unknown | data_unknown) & ~checked_mask).bit_count(),
            "diagnostics": [{"flags": f, "payload_equal": p, "count": n} for (f, p), n in sorted(diagnostics.items())]}


def evaluate(graph, name, vectors):
    common = {"graph_sha256": digest(graph), "vectors_sha256": digest(vectors)}
    try:
        common["symbolic_service"] = prove_fault_service(graph, name)
    except (ValueError, KeyError, RecursionError) as exc:
        common["symbolic_service"] = {"status": "INCOMPLETE", "reason": str(exc)}
    common["stored_fill_injection"] = inject(graph, name, vectors.read_text(encoding="ascii").splitlines())
    return common


def hsiao_linear(inputs, output):
    columns, rows = code_parts("hsiao")
    encoder, _, syndrome = CORE["hsiao"]
    properties = ((encoder, "data", "codeword", transpose(rows, 72)),
                  (syndrome, "word", "syndrome", transpose(columns, 8)))
    result = {}
    for top, operand, port, expected in properties:
        label = f"linear_{port}"
        graph = output / f"{label}.json"
        script = f"hierarchy -check -top {top}\nproc\nflatten\nopt\ntechmap\nopt\nwrite_json /proof/{graph.name}"
        code, _ = run_yosys(output, inputs, "hsiao", label, script, LIMITS["formal_seconds_per_claim"])
        actual = linear_coefficients(graph, top, operand, port) if code == 0 else None
        result[port] = {"status": "PASS" if actual == expected else "INCOMPLETE" if actual is None else "MATRIX_MISMATCH",
                        "tool_exit": code, "graph_sha256": digest(graph) if code == 0 else None,
                        "output_bits": len(expected)}
    return result


def prove_bus(name, inputs, candidate):
    miter = temporal_miter(name)
    if name == "hsiao":
        miter = miter.replace("(dec_codeword_echo_o == echo_out) &&",
                              "(dec_codeword_echo_o == echo_out) &&\n"
                              "      (dec_detected_o == (dec_corrected_o | dec_uncorrectable_o)) &&")
    (candidate / "temporal.sv").write_text(miter, encoding="ascii", newline="\n")
    limit = LIMITS["formal_seconds_per_claim"]
    script = ("read_verilog -formal -sv /proof/temporal.sv\nprep -top formal_bus -flatten\nmemory\nopt\n"
              "sat -set-def-inputs -seq 4 -set-at 1 rst_ni 0 -prove-skip 1 -prove ok 1 -verify "
              f"-timeout {limit - 12} -show-inputs -show-outputs -dump_vcd /proof/temporal_counterexample.vcd")
    code, log = run_yosys(candidate, inputs, name, "temporal", script, limit)
    status = "PASS" if code == 0 and PASS in log else "COUNTEREXAMPLE" if "model found: FAIL" in log else "INCOMPLETE"
    return {"status": status, "tool_exit": code, "log_sha256": digest(candidate / "temporal.log")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    inputs, dest = args.inputs.resolve(), args.output.resolve()
    source_hashes = read_json(inputs.parent / "layout_run.json")["source_sha256"]
    dest.mkdir(parents=True)
    for filename in ("qualify_logic.py", "reference.py", "verify_codecs.py"):
        shutil.copyfile(CAMPAIGN / filename, dest / filename)
    write_json(dest / "model_proof.json", prove_codes())
    for name in CANDIDATES:
        if any(digest(inputs / rtl) != source_hashes[rtl] for rtl in HDL[name]):
            raise ValueError(f"RTL identity differs for {name}")
        candidate = dest / name
        candidate.mkdir()
        vectors = candidate / "injection_vectors.txt"
        vectors.write_text("".join(injection_vectors(name)), encoding="ascii", newline="\n")
        top, graph = CORE[name][1], candidate / "decoder.json"
        script = f"hierarchy -check -top {top}\nproc\nflatten\nmemory\nopt\ntechmap\nopt\nwrite_json /proof/{graph.name}"
        code, _ = run_yosys(candidate, inputs, name, "decoder", script, LIMITS["formal_seconds_per_claim"])
        summary = evaluate(graph, name, vectors) if code == 0 else {"status": "INCOMPLETE", "decoder_tool_exit": code}
        print(name, summary.get("symbolic_service", summary), summary.get("stored_fill_injection", {}).get("status"), flush=True)
        summary["linear"] = hsiao_linear(inputs, candidate) if name == "hsiao" else prove_linear(name, inputs, candidate)
        summary["four_cycle_bus"] = prove_bus(name, inputs, candidate)
        write_json(candidate / "summary.json", summary)


if __name__ == "__main__":
    main()
