#!/usr/bin/env python3
"""Simulate a two-cell charge-partition experiment and lift states to logical fault masks."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import math
from pathlib import Path
import re
import shutil
import sys

from layout import CAMPAIGN, CANDIDATES, CONTRACT, digest, read_json, remaining, run_logged, utcnow, write_json
from reference import decode, encode


PARENT = CAMPAIGN.with_name("open_node_ecc_workload_ppas_r1")
sys.path.insert(0, str(PARENT))
from measure_cells import SPEC as SINGLE, deck as single_cell, model_sources, ported_card


CASES = {name: next(case for case in SINGLE["cases"] if case["id"] == source) for name, source in
         (("asap7", "asap7_tt"), ("sky130hd", "sky130_tt"), ("gf180", "gf180_typical"))}
IHP = {"id": "ihp_sg13g2_psp103_pair", "platform": "ihp-sg13g2", "corner": "mos_tt",
       "temperature_c": 25, "voltage_v": 1.2}
WIDTH_PS = CONTRACT["physics"]["width_ps"]
PARTITIONS = CONTRACT["physics"]["partitions"]
COUPLING_FF = (0, 0.08)
WINDOW_NS = (6, 8)
STRESS_MULTIPLIER = 1.15
BUDGET_SECONDS = 420
NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
NODES = ("qa", "qna", "qb", "qnb")
MEASUREMENTS = {f"{node}_{limit}": (limit, node) for node in NODES for limit in ("min", "max")}


def ihp_devices():
    return ('.lib "../models/ihp/cornerMOSlv.lib" mos_tt', ".temp 25",
            "Xpq q qb dd dd sg13_lv_pmos W=0.4u L=0.13u",
            "Xpr qb q dd dd sg13_lv_pmos W=0.4u L=0.13u",
            "Xnq q qb 0 0 sg13_lv_nmos W=0.8u L=0.13u",
            "Xnr qb q 0 0 sg13_lv_nmos W=0.8u L=0.13u",
            "Xaq q wl bl 0 sg13_lv_nmos W=0.4u L=0.13u",
            "Xar qb wl br 0 sg13_lv_nmos W=0.4u L=0.13u")


def pair_deck(case, doses, coupling, step):
    tech, voltage = case["platform"], case["voltage_v"]
    if tech == "ihp-sg13g2":
        material = ihp_devices()
    else:
        material = single_cell(case, "hold", WIDTH_PS, 0, step).splitlines()[1:]
    prefixes = re.compile(r"^[MX](?:pq|pr|nq|nr|aq|ar)\s")
    models = [row.replace("../../models", "../models") for row in material
              if row.startswith((".include ", ".lib ", ".param ", ".temp ", ".options "))]
    devices = [row for row in material if prefixes.match(row)]
    if len(devices) != 6:
        raise ValueError(f"Expected exactly six compact-model devices for {tech}")
    lines = ["GREENS two-cell charge-partition trial", *models, f"Vdd dd 0 {voltage}", f"Vbl bl 0 {voltage}",
             f"Vbr br 0 {voltage}", "Vwl wl 0 0"]
    for label, charge in zip(("a", "b"), doses, strict=True):
        rename = {"q": f"q{label}", "qb": f"qn{label}"}
        for row in devices:
            element, *tokens = row.split()
            terms = [rename.get(node, node) for node in tokens[:4]]
            lines.append(" ".join((element + label, *terms, *tokens[4:])))
        lines.append(f".ic V(q{label})={voltage} V(qn{label})=0")
        peak = 2 * charge * 1e-15 / (WIDTH_PS * 1e-12)
        lines.append(f"Ihit{label} q{label} 0 PWL(0 0 2n 0 {2 + WIDTH_PS / 2000:g}n {peak:.16g} "
                     f"{2 + WIDTH_PS / 1000:g}n 0)")
    if coupling:
        lines.append(f"Ccouple qa qb {coupling}f")
    lo, hi = WINDOW_NS
    lines.append(f".tran {step}p {hi}n 0 {step}p")
    lines.extend(f".measure tran {name} {kind} V({node}) from={lo}n to={hi}n"
                 for name, (kind, node) in MEASUREMENTS.items())
    if tech == "asap7":
        lines.append(".print tran format=csv V(qa) V(qna) V(qb) V(qnb)")
    else:
        lines.extend((".control", "run", "quit", ".endc"))
    return "\n".join((*lines, ".end", ""))


def interpret(where, case, code):
    if code != 0:
        return None
    path = where / "pair.cir.mt0"
    if not path.is_file():
        path = where / "solver.log"
    text = path.read_text(encoding="ascii", errors="replace")
    parsed = re.findall(rf"(?im)^\s*({'|'.join(MEASUREMENTS)})\s*=\s*({NUMBER})(?:\s|$)", text)
    measures = {key.lower(): float(value) for key, value in parsed}
    if len(parsed) != len(MEASUREMENTS) or set(measures) != set(MEASUREMENTS) or not all(
        math.isfinite(v) for v in measures.values()
    ):
        return None
    supply = case["voltage_v"]
    states = []
    for label in ("a", "b"):
        high, low = "q" + label, "qn" + label
        if measures[f"{high}_min"] >= supply * 0.65 and measures[f"{low}_max"] <= supply * 0.35:
            states.append("RECOVERED")
        elif measures[f"{low}_min"] >= supply * 0.65 and measures[f"{high}_max"] <= supply * 0.35:
            states.append("FLIPPED")
        else:
            states.append("UNSETTLED")
    warned = "warning" in (where / "solver.log").read_text(encoding="utf-8", errors="replace").lower()
    return {"states": states, "terminal_voltage_extrema_v": measures, "tool_warning": warned}


def copy_models(root, model_root, psp):
    models = root / "models"
    for filename, sha in model_sources().items():
        source = model_root / filename
        if digest(source) != sha:
            raise ValueError(f"Model source mismatch at {source}")
        target = models / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    if psp:
        model_root, binary, nqs_binary = psp
        target = models / "ihp"
        target.mkdir()
        for name in ("cornerMOSlv.lib", "sg13g2_moslv_mod.lib", "sg13g2_moslv_parm.lib"):
            shutil.copyfile(model_root / name, target / name)
        shutil.copyfile(binary, target / "psp103.osdi")
        shutil.copyfile(nqs_binary, target / "psp103_nqs.osdi")


def trial(root, case, runtime, xyce, deadline, records, doses, coupling=0, step=2):
    directory = root / f"trial_{len(records):03d}"
    directory.mkdir()
    (directory / "pair.cir").write_text(pair_deck(case, doses, coupling, step), encoding="ascii", newline="\n")
    code = None
    seconds = remaining(deadline, 22)
    if seconds > 2:
        if case["platform"] == "asap7":
            command = [str(xyce), "pair.cir"]
        else:
            command = ["env", "LC_ALL=C", "OMP_NUM_THREADS=1", f"SPICE_SCRIPTS={root}",
                       f"LD_LIBRARY_PATH={runtime}/usr/lib/x86_64-linux-gnu", "/usr/bin/timeout", "--kill-after=1s",
                       f"{seconds - 2}s", str(runtime / "usr/bin/ngspice"), "-n", "-b", "pair.cir"]
        code = run_logged(command, directory / "solver.log", seconds, cwd=directory)
    outcome = interpret(directory, case, code)
    records.append({"trial": directory.name, "charges_fc": doses, "coupling_ff": coupling,
                    "max_step_ps": step, "exit": code, "observation": outcome})
    return outcome["states"] if outcome else None


def bracket_response(apply, low=0.0, high=0.125):
    if apply((0, 0)) != ["RECOVERED", "RECOVERED"]:
        return None
    while high <= 256:
        states = apply((high, 0))
        if states == ["FLIPPED", "RECOVERED"]:
            break
        if states != ["RECOVERED", "RECOVERED"]:
            return None
        low, high = high, high * 2
    else:
        return None
    while high - low > max(0.002, 0.015 * low):
        mid = (high + low) / 2
        states = apply((mid, 0))
        if states == ["RECOVERED", "RECOVERED"]:
            low = mid
        elif states == ["FLIPPED", "RECOVERED"]:
            high = mid
        else:
            return None
    if apply((low, 0), step=1) != ["RECOVERED", "RECOVERED"] or apply((high, 0), step=1) != ["FLIPPED", "RECOVERED"]:
        return None
    return [low, high]


def execute_case(out, case, runtime, xyce, deadline):
    name = case["platform"]
    root = out / name
    root.mkdir()
    if name == "asap7":
        card, _ = ported_card(out / "models" / "7nm_TT_160803.pm", None)
        (root / "port.spice").write_text(card, encoding="ascii", newline="\n")
    else:
        spice = "set ngbehavior=hs\n" if name == "gf180" else "* Workspace-local simulator startup\n"
        if name == "ihp-sg13g2":
            spice += f"pre_osdi {out}/models/ihp/psp103.osdi\npre_osdi {out}/models/ihp/psp103_nqs.osdi\n"
        (root / "spinit").write_text(spice, encoding="ascii", newline="\n")
        # Each planar trial resolves the shared model files through its case root.
        (root / "models").symlink_to("../models", target_is_directory=True)
    records = []

    def apply(doses, coupling=0, step=2):
        return trial(root, case, runtime, xyce, deadline, records, doses, coupling, step)

    bracket = bracket_response(apply)
    pulse_trials = []
    if bracket:
        q = STRESS_MULTIPLIER * bracket[1]
        for coupling in COUPLING_FF:
            for parts in PARTITIONS:
                states = apply(tuple(q * fraction for fraction in parts), coupling)
                pulse_trials.append({"trial": records[-1]["trial"], "partitions": parts, "coupling_ff": coupling,
                                     "states": states})
    write_json(root / "trials.json", {"case": case, "hold_bracket_fc": bracket, "partitions": pulse_trials,
                                     "trials": records})
    print(name, "bracket", bracket, "pair trials", len(pulse_trials), flush=True)


def translate(name, states, depth):
    if states is None or "UNSETTLED" in states:
        return None
    payload = 0xAA55AA55AA55AA55
    word = encode(name, payload)
    charged_positions = [i for i in range(CANDIDATES[name]["word_bits"]) if word >> i & 1][:2]
    masks = [0] * depth
    for i, state in enumerate(states):
        if state == "FLIPPED":
            masks[i % depth] |= 1 << charged_positions[i // depth]
    responses = [decode(name, word ^ fault) for fault in masks]
    return {"depth": depth, "payload_hex": f"{payload:016x}", "word_fault_hex": [f"{fault:x}" for fault in masks],
            "reacted_flags": [flags for _, flags in responses],
            "delivered_payloads": sum(flags != 5 and recovered == payload for recovered, flags in responses)}


def run(output, source_models, runtime, xyce, ihp_models, ihp_osdi, ihp_nqs_osdi, fin_root):
    start = utcnow()
    deadline = start + timedelta(seconds=BUDGET_SECONDS)
    output.mkdir(parents=True)
    shutil.copyfile(Path(__file__), output / "pair_physics.py")
    shutil.copyfile(CAMPAIGN / "contract.json", output / "contract.json")
    verified_solvers = {}
    for role, path in (("ngspice", runtime / "usr/bin/ngspice"), ("xyce", xyce)):
        checksum = digest(path)
        if checksum != SINGLE["solvers"][role]["binary_sha256"]:
            raise ValueError(f"The {role} binary differs from the prior compact-model tool receipt")
        verified_solvers[role] = checksum
    psp_args = (ihp_models, ihp_osdi, ihp_nqs_osdi)
    if any(psp_args) and not all(psp_args):
        raise ValueError("Supply the IHP model directory and both compiled PSP libraries together")
    psp = psp_args if all(psp_args) else None
    copy_models(output, source_models, psp)
    cases = {**CASES, "ihp-sg13g2": IHP} if psp else CASES
    write_json(output / "run.json", {"started_utc": start.isoformat(), "deadline_utc": deadline.isoformat(),
                                     "solvers": verified_solvers, "case_ids": cases,
                                     "model_sha256": {p.relative_to(output).as_posix(): digest(p)
                                                      for p in sorted((output / "models").rglob("*")) if p.is_file()}})
    fin_root.mkdir(parents=True)
    shutil.copytree(output / "models", fin_root / "models")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(execute_case, fin_root if case["platform"] == "asap7" else output,
                               case, runtime, xyce, deadline) for case in cases.values()]
        for future in futures:
            future.result()
    # Keep the literal input path layout while omitting one repeated model symlink.
    shutil.copytree(fin_root / "asap7", output / "asap7", ignore=shutil.ignore_patterns("models"))


def derive(raw):
    receipt = read_json(raw / "run.json")
    for path, sha in receipt["model_sha256"].items():
        if digest(raw / path) != sha:
            raise ValueError(f"Compact model differs at {path}")
    for source in (Path(__file__), CAMPAIGN / "contract.json"):
        if digest(source) != digest(raw / source.name):
            raise ValueError(f"Physics input differs at {source.name}")
    rows = {}
    for name, case in receipt["case_ids"].items():
        root = raw / case["platform"]
        row = read_json(root / "trials.json")
        states = {}
        for t in row["trials"]:
            path = root / t["trial"]
            if (path / "pair.cir").read_text(encoding="ascii") != pair_deck(
                case, t["charges_fc"], t["coupling_ff"], t["max_step_ps"]
            ):
                raise ValueError(f"Different current profile at {path}")
            observation = interpret(path, case, t["exit"])
            if observation != t["observation"]:
                raise ValueError(f"Different terminal data at {path}")
            states[t["trial"]] = observation["states"] if observation else None
        examples = []
        for point in row["partitions"]:
            step = states[point["trial"]]
            if step != point["states"]:
                raise ValueError("Logical faults disagree with the compact-model state")
            examples.append({**point, "logical": {code: [translate(code, step, depth) for depth in (1, 2)]
                                                 for code in CANDIDATES}})
        rows[name] = {"cell": case, "hold_bracket_fc": row["hold_bracket_fc"], "solver_trials": len(row["trials"]),
                      "partitions": examples}
    return {"paired_charge_width_ps": WIDTH_PS, "charge_scale_of_flip_end": STRESS_MULTIPLIER,
            "unavailable_models": ["ihp-sg13g2"] if "ihp-sg13g2" not in rows else [],
            "coupling_ff": COUPLING_FF, "cases": rows, "field_upset_rate": None, "calibrated_physical_bit_map": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    execute = subs.add_parser("run")
    required = ("output", "source_models", "runtime", "xyce", "fin_root")
    for name in required:
        execute.add_argument("--" + name.replace("_", "-"), type=Path, required=True)
    execute.add_argument("--ihp-models", type=Path)
    execute.add_argument("--ihp-osdi", type=Path)
    execute.add_argument("--ihp-nqs-osdi", type=Path)
    inspect = subs.add_parser("derive")
    inspect.add_argument("raw", type=Path)
    inspect.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "derive":
        write_json(args.output, derive(args.raw))
    else:
        paths = {name: getattr(args, name).resolve() if getattr(args, name) else None
                 for name in (*required, "ihp_models", "ihp_osdi", "ihp_nqs_osdi")}
        run(**paths)


if __name__ == "__main__":
    main()
