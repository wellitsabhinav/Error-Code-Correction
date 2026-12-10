"""Independently prove the emitted external bit layout after Yosys elaboration."""

import argparse
from functools import lru_cache
from pathlib import Path
import shutil

from campaign import architecture_controls, prepare
from common import BUDGET, DEFAULT_RAW, digest, read_json, run_logged, state, worker_lock, write_json
from formal import verify_receipt
from matrix import transform


def prove_elaborated(candidate, path):
    module = read_json(path)["modules"]["p3_codec"]
    ports, names = module["ports"], module["netnames"]
    code = candidate.code
    drivers = {}
    for cell in module["cells"].values():
        for name, direction in cell["port_directions"].items():
            if direction == "output":
                for position, bit in enumerate(cell["connections"][name]):
                    drivers[bit] = (cell, name, position)
    parameters = {bit: (port, i) for port, entry in ports.items() if entry["direction"] == "input"
                  for i, bit in enumerate(entry["bits"])}
    levels = []

    def symbol(index, time):
        if time < 0:
            raise ValueError("Earlier state can influence the elaborated bit layout")
        return 1 << (1 + (code.k + code.n) * time + index)

    for write in (False, True):
        @lru_cache(maxsize=None)
        def value(bit, time):
            if bit in ("0", "1"):
                return int(bit)
            if bit in parameters:
                port, position = parameters[bit]
                if port in ("clk_i", "rst_ni", "valid_i"):
                    return 1
                if port == "write_i":
                    return int(write)
                return symbol(position + (code.k if port == "dec_codeword_i" else 0), time)
            if bit not in drivers:
                raise ValueError(f"Undriven signal in elaborated layout: {bit}")
            cell, point, index = drivers[bit]
            nets = cell["connections"]
            kind = cell["type"]

            def op(port, when=time, lane=index):
                return value(nets[port][lane], when) if lane < len(nets[port]) else 0

            if kind == "$dff" and point == "Q":
                return op("D", time - 1)
            if kind == "$mux" and point == "Y":
                selector = op("S", lane=0)
                if selector in (0, 1):
                    return op("B" if selector else "A")
            if kind == "$xor" and point == "Y":
                return op("A") ^ op("B")
            if kind in ("$not", "$logic_not") and point == "Y":
                return 1 ^ op("A")
            if kind in ("$logic_and", "$and") and point == "Y":
                left, right = op("A"), op("B")
                if left in (0, 1):
                    return right if left else 0
                if right in (0, 1):
                    return left if right else 0
            raise ValueError(f"Nonlinear or unsupported operation in encoder/adapter cone: {kind}")

        def expect(bits, time, reference, scope):
            observed = [value(bit, time) for bit in bits]
            if observed != reference:
                difference = next(i for i, (a, b) in enumerate(zip(observed, reference)) if a != b)
                raise ValueError(f"External layout mismatch in {scope} at bit {difference}")
            levels.append(scope)

        if write or not candidate.exclusive:
            encoding_basis = [code.encode(1 << i) for i in range(code.k)]
            word = [sum(symbol(i, 0) for i, row in enumerate(encoding_basis) if row >> pos & 1)
                    for pos in range(code.n)]
            expect(ports["enc_codeword_o"]["bits"], candidate.latency + 1, word, "encoded_word")
        if not write:
            launch_horizon = 3 if candidate.architecture == "input_cuts" else 1
            columns = [transform(c, candidate.basis) for c in code.wire_columns]
            syndromes = [sum(symbol(code.k + i, 0) for i, col in enumerate(columns) if col >> s & 1)
                         for s in range(code.r)]
            expect(names["syndrome"]["bits"], launch_horizon, syndromes, "external_syndrome")
            decoder_raw_horizon = 2 if candidate.architecture in ("syndrome_cuts", "output_retimed") else launch_horizon
            expect(names["fix_decoded.raw"]["bits"], decoder_raw_horizon,
                   [symbol(code.k + i, 0) for i in code.data_positions], "correction_payload_wire_order")
            expect(ports["dec_codeword_echo_o"]["bits"], 2, [symbol(code.k + i, 0) for i in range(code.n)],
                   "received_word_echo")
    return sorted(set(levels))


def audit(root, candidate, proof):
    directory = root / "formal-layout" / candidate.identity
    receipt = directory / "record.json"
    if receipt.is_file():
        result = read_json(receipt)
        verify_receipt(directory, result)
        return result
    directory.mkdir(parents=True)
    dut = (root / proof["artifact_reference"]).with_name("dut.sv")
    shutil.copyfile(dut, directory / "dut.sv")
    if digest(directory / "dut.sv") != proof["rtl_sha256"]:
        raise ValueError("Layout proof is on different RTL bytes")
    status, reason, verified = "PASS", None, []
    try:
        code = run_logged(["yosys", "-Q", "-p", "read_verilog -sv dut.sv; prep -top p3_codec -flatten; "
                           "write_json rtl.json"], directory / "layout.log", BUDGET["formal_timeout_seconds"], cwd=directory)
        if code != 0:
            raise ValueError("Yosys layout audit elaboration failed")
        verified = prove_elaborated(candidate, directory / "rtl.json")
    except (KeyError, ValueError) as exc:
        status, reason = "FAIL", str(exc)
    outcome = {
        "candidate_id": candidate.identity, "code_id": candidate.code.code_id, "status": status,
        "error": reason, "rtl_sha256": proof["rtl_sha256"], "evidence_class": "ELABORATED_EXTERNAL_GF2_LAYOUT",
        "checks": verified, "artifact_reference": receipt.relative_to(root).as_posix(),
        "artifact_sha256": {path.name: digest(path) for path in directory.iterdir() if path.is_file()},
    }
    write_json(receipt, outcome)
    return outcome


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    args = cli.parse_args()
    root = args.raw.resolve()
    state(root)
    with worker_lock(root, "layout-audit"):
        pool = prepare(root).candidates
        from campaign import output_retiming
        pool.update({cand.identity: cand for cand in (*architecture_controls().values(), output_retiming())})
        seen = set()
        for source in sorted((root / "formal").glob("*/*/record.json")):
            proof = read_json(source)
            ident = proof["candidate_id"]
            if ident in pool and ident not in seen and proof["status"] == "PASS":
                seen.add(ident)
                result = audit(root, pool[ident], proof)
                print(ident, result["status"], result["error"] or "", flush=True)


if __name__ == "__main__":
    main()
