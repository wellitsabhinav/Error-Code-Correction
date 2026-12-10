#!/usr/bin/env python3
"""Check the registered SECDED interface against independent matrix vectors."""

import argparse
from datetime import timedelta
from itertools import combinations
import os
from pathlib import Path
import shutil
import subprocess

from run_campaign import ARCHITECTURES, CAMPAIGN, CONTRACT, ROOT, write_text
from codeforge.gf2 import encode
from green_ecc_phy.matrices import conventional_extended_hamming, hsiao_odd_column
from research.phase3.common import digest, run_logged, utcnow, write_json


PAYLOADS = (0, 0x0123456789ABCDEF)
BENCH = CAMPAIGN / "tb_service.sv"
PASS_LINE = "NODE_SERVICE_PASS vectors=5260"


def reference_word(architecture, payload):
    if architecture == "extended_hamming":
        definition = conventional_extended_hamming(k=64)
        systematic = encode(payload, definition["G"])
        return sum(((systematic >> bit) & 1) << (position - 1)
                   for bit, position in enumerate(definition["native_coordinate_order"]))
    definition = hsiao_odd_column(k=64, redundancy=8)
    return encode(payload, definition["G"])


def vectors(architecture):
    for payload in PAYLOADS:
        encoded = reference_word(architecture, payload)
        for weight in range(3):
            for positions in combinations(range(72), weight):
                mask = sum(1 << position for position in positions)
                yield f"{payload:016x} {encoded:018x} {encoded ^ mask:018x} {weight}\n"
        yield f"{payload:016x} {encoded:018x} {encoded ^ 7:018x} 3\n"


def check_service(architecture, work, sources, held=None):
    work.mkdir(parents=True, exist_ok=False)
    write_text(work / "vectors.txt", "".join(vectors(architecture)))
    found = {tool: shutil.which(tool) for tool in ("iverilog", "vvp")}
    started = utcnow()
    uses_gate_models = held is not None
    receipt = {
        "architecture": architecture,
        "simulation": "zero_delay_routed_netlist" if uses_gate_models else "rtl",
        "started_utc": started.isoformat(),
        "deadline_utc": (started + timedelta(seconds=100)).isoformat(),
        "bench_sha256": digest(BENCH),
        "vectors_sha256": digest(work / "vectors.txt"),
        "simulation_inputs_sha256": {path.name: digest(path) for path in sources},
        "simulator_sha256": {tool: digest(Path(executable)) for tool, executable in found.items() if executable},
        "held_state": held,
        "waveform_sha256": None,
        "status": "UNAVAILABLE",
    }
    write_json(work / "inputs.json", receipt)
    if all(found.values()):
        version = subprocess.run([found["iverilog"], "-V"], capture_output=True, timeout=10)
        version_lines = version.stdout.decode("utf-8", errors="replace").splitlines()
        receipt["iverilog_version"] = version_lines[0] if version_lines else None
        top = CONTRACT["rtl"][architecture]["top"]
        backend = Path(found["iverilog"]).parent.parent / "lib" / "ivl"
        # This Windows build passes its backend path unquoted to cmd.exe.
        relative_backend = os.name == "nt" and (backend / "ivlpp.exe").is_file() and " " in str(backend)
        runtime = backend if relative_backend else work
        compiler_flags = ["-B", "."] if relative_backend else []
        executable = work / "service.vvp"
        code = run_logged(
            [found["iverilog"], *compiler_flags, "-g2012", "-s", "tb_service", f"-DDUT={top}",
             "-o", str(executable), str(BENCH), *map(str, sources)], work / "compile.log", 35, cwd=runtime,
        )
        if code == 0:
            args = [f"+vectors={(work / 'vectors.txt').as_posix()}"]
            if held is not None:
                args.extend([f"+vcd={(work / 'held.vcd').as_posix()}", f"+held={held}"])
            code = run_logged([found["vvp"], str(executable), *args], work / "simulation.log", 45, cwd=runtime)
            transcript = (work / "simulation.log").read_text(encoding="utf-8", errors="replace")
            if code == 0 and PASS_LINE in transcript.splitlines():
                receipt["status"] = "PASS"
            if (work / "held.vcd").is_file():
                receipt["waveform_sha256"] = digest(work / "held.vcd")
        receipt["exit_code"] = code
        if receipt["status"] != "PASS":
            receipt["status"] = "FAILED"
    write_json(work / "receipt.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    results = {}
    for architecture in ARCHITECTURES:
        inputs = [*CONTRACT["rtl"][architecture]["sources"], *CONTRACT["rtl"]["common"]]
        results[architecture] = check_service(architecture, args.output.resolve() / architecture,
                                              [ROOT / source for source in inputs])
        print(architecture, results[architecture]["status"], flush=True)
    return int(any(row["status"] != "PASS" for row in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
