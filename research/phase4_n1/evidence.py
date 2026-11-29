"""Read and cross-check the Phase III identities, traces and linear RTL."""

from collections import Counter
import csv
from dataclasses import dataclass
from functools import cached_property
import json
from pathlib import Path
import random
import re
import sys
import tempfile

from preflight import CONTRACT, PHYSICAL, PARENT, REPO, digest, read_json, verified
from common import CAMPAIGN as PHASE3, guest_path, run_logged, wsl
from matrix import Code
from power import frozen_dependencies
from workload import IDLE, WRITE, materialize, workload

SIDES = ("encoder", "decoder")
PERIOD_PS = PHYSICAL["clock_period_ns"] * 1000
MANIFEST = PHASE3 / "results/manifest.json"


class Archive:
    def __init__(self, parent=PARENT):
        self.parent = parent
        self.manifest = read_json(MANIFEST)
        service = CONTRACT["service"]
        matrix = verified(PHASE3 / "results/matrix_properties.csv",
                          self.manifest["published_sha256"]["matrix_properties.csv"])
        with matrix.open(encoding="utf-8", newline="") as stream:
            row = next(row for row in csv.DictReader(stream) if row["code_id"] == service["code_id"])
        k, r = int(row["k"]), int(row["matrix_rank"])
        columns = tuple(json.loads(row["ordered_systematic_columns"]))
        self.code = Code(row["construction"], columns[:k], r,
                         tuple(json.loads(row["wire_data_positions"])),
                         tuple(json.loads(row["wire_check_positions"])))
        self.code.validate()
        if (self.code.code_id != service["code_id"] or self.code.matrix_id != service["matrix_sha256"]
                or self.code.columns != columns):
            raise ValueError("The Phase III parity-check matrix or wire ordering disagrees")

    def receipt(self, path):
        return read_json(verified(self.parent / path, self.manifest["raw_receipts"][path]))

    def control(self, name):
        design = PHYSICAL["controls"][name]
        job = f"route-{design}-seed17-10ns"
        route_path = f"eda/{job}/record.json"
        route = self.receipt(route_path)
        spec = route["spec"]
        if (route["eligibility"] != "ADMITTED" or not route["route_complete"]
                or route["detail_route_drc_markers"] != 0 or not route["setup_pass"]
                or not route["hold_pass"] or spec["seed"] != PHYSICAL["seed"]
                or spec["clock_period_ns"] != PHYSICAL["clock_period_ns"] or spec["image"] != PHYSICAL["image"]
                or spec["liberty_sha256"] != PHYSICAL["liberty_sha256"]
                or spec["pvt"] != PHYSICAL["pvt"] or spec["qualification"]["candidate_id"] != design):
            raise ValueError(f"Incompatible physical control: {name}")
        rtl = verified(self.parent / f"source/{design}/codec.sv", spec["qualification"]["rtl_sha256"])
        prefix = f"results/sky130hd/p3_codec/seed17"
        files = {name: verified(self.parent / f"eda/{job}/{prefix}/{name}",
                                route["artifact_sha256"][f"{prefix}/{name}"])
                 for name in ("6_final.v", "6_final.spef", "6_final.odb", "6_final.sdc")}
        return {"label": name, "job": job, "rtl": rtl, "files": files, "route": route, "receipt": route_path}

    def activity(self, control, workload_name):
        prefix = f"activity/{control['job']}/{workload_name}"
        path = f"{prefix}/record.json"
        row = self.receipt(path)
        config, result = row["config"], row["results"]["B"]
        if (row["status"] != "ADMITTED" or result["eligibility"] != "ADMITTED" or row["unknown_bit_time_ps"] != 0
                or not row["primary_activity_match"] or result["direct_pin_fraction"] < 0.95
                or not result["direct_pins_unchanged"] or not config["exclusive"]
                or config["physical_identity"] != control["job"] or config["scenario"] != workload_name
                or config["code_id"] != self.code.code_id or config["latency_cycles"] != 1
                or config["clock_period_ns"] * 1000 != PERIOD_PS
                or any(config["physical_artifact_sha256"][name] != digest(file)
                       for name, file in control["files"].items())):
            raise ValueError(f"Incompatible Method B record: {path}")
        return row, path

    def trace(self, name, controls):
        primary, source = self.activity(controls["D1"], name)
        meta = primary["workload"]
        rows = tuple(workload(self.code, name, meta["stimulus_cycles"], exclusive=True))
        with tempfile.TemporaryDirectory(prefix="greens-p4-fixture-") as tmp:
            restored = materialize(self.code, rows, Path(tmp), PERIOD_PS, True)
        if restored != meta:
            raise ValueError(f"Generated Phase III fixture disagrees with {source}")
        outputs = {}
        for label, control in controls.items():
            record, path = self.activity(control, name)
            if record["workload"] != meta or record["scoreboard"] != primary["scoreboard"]:
                raise ValueError(f"Workload or operation denominator differs: {path}")
            wave_name = "window.vcd.gz"
            wave = verified((self.parent / path).parent / wave_name, record["artifact_sha256"][wave_name])
            outputs[label] = (record["results"]["B"], path, wave)
        trace = trace_from_transactions(self.code, rows)
        return trace, outputs, meta


def trace_from_transactions(code, rows):
    trace = []
    for row in rows:
        word = code.encode(row.decoder_data)
        for coordinate in row.fault_coordinates:
            word ^= 1 << code.wire_positions[coordinate]
        trace.append((row.operation, row.encoder_data, word))
    return trace


def active(side, operation):
    return operation == WRITE if side == "encoder" else operation not in (WRITE, IDLE)


def sequence(trace, side):
    index = SIDES.index(side) + 1
    # Same initial reset state and four drain cycles as the archived window.
    return [(False, 0)] + [(active(side, row[0]), row[index]) for row in trace] + [(False, 0)] * 4


def boundaries(trace, side):
    operands = {"AI": [], "IA": []}
    bins = Counter(dict.fromkeys(("AA", "AI", "IA", "II"), 0))
    pairs = sequence(trace, side)
    for (before, prev), (after, now) in zip(pairs, pairs[1:]):
        key = ("A" if before else "I") + ("A" if after else "I")
        bins[key] += 1
        if key in operands:
            operands[key].append(prev if before else now)
    return operands, bins


def parity(a, word):
    return (a & word).bit_count() & 1


@dataclass(frozen=True)
class Network:
    module: str
    operand: str
    width: int
    masks: dict
    output_masks: tuple

    @cached_property
    def node_masks(self):
        return tuple(self.masks.values())


def rtl_network(archive, side, rtl):
    code = archive.code
    module, port, width = ("p3_parity", "data", code.k) if side == "encoder" else (
        "p3_syndrome", "word", code.n)
    body = rtl.read_text(encoding="ascii").split(f"module {module}(", 1)[1].split("endmodule", 1)[0]
    tokens = {f"{port}[{i}]": 1 << (i if side == "encoder" else code.wire_positions[i])
              for i in range(width)}
    gates, outputs = {}, {}
    for raw in body.splitlines()[1:]:
        line = raw.strip()
        if not line:
            continue
        gate = re.fullmatch(r"wire (x\d+) = (\S+) \^ (\S+);", line)
        output = re.fullmatch(r"assign q\[(\d+)\] = (\S+);", line)
        if gate:
            tokens[gate[1]] = gates[gate[1]] = tokens[gate[2]] ^ tokens[gate[3]]
        elif output:
            outputs[int(output[1])] = tokens[output[2]]
        else:
            raise ValueError(f"Unexpected line in frozen linear RTL {module}: {line}")
    forms = tuple(outputs[i] for i in range(code.r))
    expected = (tuple(form & ((1 << code.k) - 1) for form in code.forms())
                if side == "encoder" else
                tuple(sum((column >> r & 1) << i for i, column in enumerate(code.wire_columns))
                      for r in range(code.r)))
    if forms != expected:
        raise ValueError(f"{module} does not implement the parent H matrix")
    return Network(module, port, width, gates, forms)


def verify_rtl(archive, networks, rtl, directory):
    """Check source coefficients against every basis input and 16 dense samples."""
    directory.mkdir(exist_ok=True, parents=True)
    lines = ["module check;", "  initial begin"]
    checks, declarations = [], []
    rng = random.Random(CONTRACT["screen"]["search_seed"])
    for side, net in networks.items():
        width, node_count = net.width, len(net.node_masks)
        output_count = len(net.output_masks)
        declarations.extend([
            f"  reg [{width - 1}:0] {side}_x;",
            f"  wire [{output_count - 1}:0] {side}_q;",
            f"  {net.module} {side}(.{net.operand}({side}_x), .q({side}_q));",
        ])
        dump = "{" + ", ".join(f"{side}.{name}" for name in reversed(net.masks)) + "}"
        samples = [0] + [1 << i for i in range(width)] + [rng.getrandbits(width) for _ in range(16)]
        for word in samples:
            operand = word if side == "encoder" else sum(
                (word >> bit & 1) << i for i, bit in enumerate(archive.code.wire_positions))
            signature = sum(parity(mask, word) << i for i, mask in enumerate(net.node_masks))
            output = sum(parity(mask, word) << i for i, mask in enumerate(net.output_masks))
            lines.extend([
                f"    {side}_x = {width}'h{operand:x}; #1;",
                f"    if ({dump} !== {node_count}'h{signature:x}"
                f" || {side}_q !== {output_count}'h{output:x})"
                f' $fatal(1, "{side} coefficient mismatch at {word:x}");',
            ])
        checks.append({"module": net.module, "vectors": len(samples), "internal_nodes": node_count,
                       "output_nodes": output_count})
    lines.insert(1, "\n".join(declarations))
    lines.extend(['    $display("COEFFICIENTS_PASS");', "    $finish;", "  end", "endmodule"])
    bench = directory / "coefficients_tb.sv"
    bench.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    executable = directory / "coefficients.vvp"
    if sys.platform == "win32":
        tools = frozen_dependencies(PARENT)
        sim = wsl(guest_path(tools["sim"]), "-B", guest_path(tools["sim"].parents[1] / "lib/ivl"))
        vvp = wsl(guest_path(tools["vvp"]))
        exe, source, frozen = map(guest_path, (executable, bench, rtl))
    else:
        sim, vvp = ["iverilog"], ["vvp"]
        exe, source, frozen = map(str, (executable, bench, rtl))
    # The archived design uses a Verilog identifier reserved by SystemVerilog.
    if run_logged([*sim, "-g2005", "-s", "check", "-o", exe, source, frozen],
                  directory / "compile.log", 30) != 0:
        raise ValueError("The coefficient testbench did not compile")
    simulation = directory / "sim.log"
    if (run_logged([*vvp, exe], simulation, 30) != 0
            or b"COEFFICIENTS_PASS" not in simulation.read_bytes()):
        raise ValueError("The Phase III RTL coefficient check failed")
    return checks
