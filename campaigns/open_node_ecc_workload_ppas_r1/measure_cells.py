#!/usr/bin/env python3
"""Run and derive the bounded six-transistor SRAM schematic experiments."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from itertools import product
import math
import os
from pathlib import Path
import re
import shutil

from measure_workload import CAMPAIGN, digest, guest_path, read_json, run_logged, utcnow, wsl, write_json
from device_leakage import CARDS, SWITCHES, xyce_card


SPEC_PATH = CAMPAIGN / "device_contract.json"
SPEC = read_json(SPEC_PATH)
CIRCUIT = SPEC["circuit"]
MEASURE = {"qmin": ("min", "V(q)"), "qmax": ("max", "V(q)"),
           "qbmin": ("min", "V(qb)"), "qbmax": ("max", "V(qb)"),
           "ivdd": ("avg", "I(Vdd)"), "ivbl": ("avg", "I(Vbl)"),
           "ivbr": ("avg", "I(Vbr)"), "ivwl": ("avg", "I(Vwl)")}
SIGNATURE = re.compile(r"(?im)^\s*(" + "|".join(MEASURE) + r")\s*=\s*([-+.\deE]+)(?=\s|$)")


def write_ascii(path, value):
    path.write_text(value, encoding="ascii", newline="\n")


def engine(case):
    return "xyce" if case["platform"] == "asap7" else "ngspice"


def ported_card(path, intervention):
    source = path.read_text(encoding="ascii")
    card = xyce_card(source)
    pieces = re.split(r"(?im)^\.model\s+(\w+)\b", card)
    flags = {}
    for index in range(1, len(pieces), 2):
        model = pieces[index]
        if model not in ("nmos_sram", "pmos_sram"):
            continue
        if intervention:
            if intervention not in ("igcmod", "gidlmod"):
                raise ValueError("Unknown BSIM-CMG branch")
            regex = rf"(?i)(\b{intervention}\s*=\s*)1\b"
            pieces[index + 1], changes = re.subn(regex, r"\g<1>0", pieces[index + 1])
            if changes != 1:
                raise ValueError(f"Unexpected {intervention} for {model}")
        flags[model] = {flag: int(re.search(rf"(?i)\b{flag}\s*=\s*(\d+)", pieces[index + 1])[1])
                        for flag in SWITCHES}
    if len(flags) != 2:
        raise ValueError("Expected both ASAP7 SRAM device flavors")
    return pieces[0] + "".join(f".model {name}{body}" for name, body in zip(pieces[1::2], pieces[2::2])), flags


def deck(case, bias, width_ps, charge_fc, max_step_ps):
    tech, voltage = case["platform"], case["voltage_v"]
    geometry = SPEC["cell_geometry"][tech]
    nmos, pmos = geometry["nmos_model"], geometry["pullup_model"]
    if tech == "asap7":
        prefix = "M"
        includes = [".include ../port.spice", f".options device temp={case['temperature_c']}"]
        length = geometry["gate_length_nm"]
        fins = case.get("pulldown_fins", geometry["pulldown_fins"])
        up = f"L={length}n NFIN={geometry['pullup_fins']}"
        down = f"L={length}n NFIN={fins}"
        access = f"L={length}n NFIN={geometry['access_fins']}"
    else:
        prefix = "X"
        model_dir = "../../models"
        if tech == "sky130":
            paths = SPEC["planar_model_sha256"]
            includes = [f'.include "{model_dir}/{name}"' for name in paths
                        if name.startswith("sky130/") and not name.endswith(".pm3.spice")]
        else:
            directory = model_dir + "/gf180/models/ngspice"
            includes = [f'.include "{directory}/design.ngspice"', f'.lib "{directory}/sm141064.ngspice" typical',
                        ".param sw_stat_global=0 sw_stat_mismatch=0"]
        includes.append(f".temp {case['temperature_c']}")
        up = f"W={geometry['pullup_width_um']}u L={geometry['pullup_length_um']}u"
        down = f"W={geometry['pulldown_width_um']}u L={geometry['nmos_length_um']}u"
        access = f"W={geometry['access_width_um']}u L={geometry['nmos_length_um']}u"
    read_start = CIRCUIT["read_rise_start_ns"] * 1e-9
    read_end = read_start + CIRCUIT["read_rise_time_ps"] * 1e-12
    wordline = f"PWL(0 0 {read_start:.16g} 0 {read_end:.16g} {voltage})" if bias == "read" else "0"
    start = CIRCUIT["launch_ns"] * 1e-9
    pulse_s = width_ps * 1e-12
    peak_a = 2 * charge_fc * 1e-15 / pulse_s
    observe_start, end = CIRCUIT["settle_observe_ns"]
    lines = ["GREENS schematic 6T SRAM and triangular current pulse", *includes,
             f"Vdd dd 0 {voltage}", f"Vbl bl 0 {voltage}", f"Vbr br 0 {voltage}", f"Vwl wl 0 {wordline}",
             f"{prefix}pq q qb dd dd {pmos} {up}", f"{prefix}pr qb q dd dd {pmos} {up}",
             f"{prefix}nq q qb 0 0 {nmos} {down}", f"{prefix}nr qb q 0 0 {nmos} {down}",
             f"{prefix}aq q wl bl 0 {nmos} {access}", f"{prefix}ar qb wl br 0 {nmos} {access}",
             f".ic V(q)={voltage} V(qb)=0",
             f"Ihit q 0 PWL(0 0 {start:.16g} 0 {start + pulse_s / 2:.16g} {peak_a:.16g} {start + pulse_s:.16g} 0)",
             f".tran {max_step_ps}p {end}n 0 {max_step_ps}p"]
    capacitance = case.get("added_ff_per_node", 0)
    if capacitance:
        lines.extend((f"Cq q 0 {capacitance}f", f"Cqb qb 0 {capacitance}f"))
    lines.extend(f".measure tran {name} {measure} {node} from={observe_start}n to={end}n"
                 for name, (measure, node) in MEASURE.items())
    if tech == "asap7":
        lines.append(".print tran format=csv precision=10 V(q) V(qb)")
    else:
        lines.extend((".control", "run", "quit", ".endc"))
    return "\n".join((*lines, ".end", ""))


def parse_trial(path, case, status):
    transcript = path / "solver.log"
    if status is None or status != 0 or not transcript.is_file():
        return {"state": "UNAVAILABLE", "measures": None, "model_warning": False}
    text = transcript.read_text(encoding="utf-8", errors="replace")
    mt0 = path / "cell.cir.mt0"
    result = mt0.read_text(encoding="ascii") if mt0.is_file() else text
    matches = SIGNATURE.findall(result)
    measures = {name.lower(): float(number) for name, number in matches}
    if (len(matches) != len(MEASURE) or set(measures) != set(MEASURE)
            or any(not math.isfinite(value) for value in measures.values())
            or re.search(r"(?im)^\s*(?:error\b|.*timestep too small|.*analysis aborted)", text)):
        return {"state": "INVALID_SOLVER_OUTPUT", "measures": None, "model_warning": False}
    high = case["voltage_v"] * CIRCUIT["high_threshold_fraction"]
    low = case["voltage_v"] * CIRCUIT["low_threshold_fraction"]
    state = "UNSETTLED"
    if measures["qmin"] >= high and measures["qbmax"] <= low:
        state = "RECOVERED"
    elif measures["qbmin"] >= high and measures["qmax"] <= low:
        state = "FLIPPED"
    return {"state": state, "measures": measures,
            "model_warning": bool(re.search(r"(?im)\bwarning\b", text))}


def setup_case(out, case):
    out.mkdir()
    if engine(case) == "xyce":
        original = out.parent / "models" / f"7nm_{case['corner']}_160803.pm"
        model, _ = ported_card(original, case.get("disabled_switch"))
        write_ascii(out / "port.spice", model)
    else:
        startup = "set ngbehavior=hs\n" if case["platform"] == "gf180" else "* Native ngspice syntax\n"
        write_ascii(out / "spinit", startup)


def run_trial(out, case, ngspice, xyce, deadline, observations, bias, width, charge, step):
    trial = out / f"trial_{len(observations):03d}"
    trial.mkdir()
    write_ascii(trial / "cell.cir", deck(case, bias, width, charge, step))
    seconds = min(CIRCUIT["per_trial_seconds"], int((deadline - utcnow()).total_seconds()))
    status = None
    if seconds > 2:
        if engine(case) == "xyce":
            command = [str(xyce), "cell.cir"]
        else:
            libraries = guest_path(ngspice / "usr/lib/x86_64-linux-gnu")
            command = wsl("env", f"LD_LIBRARY_PATH={libraries}", f"SPICE_SCRIPTS={guest_path(out)}",
                          "LC_ALL=C", "OMP_NUM_THREADS=1", "/usr/bin/timeout", "--kill-after=1s", f"{seconds - 2}s",
                          guest_path(ngspice / "usr/bin/ngspice"), "-n", "-b", "cell.cir")
        status = run_logged(command, trial / "solver.log", seconds, cwd=trial)
    result = parse_trial(trial, case, status)
    observations.append({"directory": trial.name, "bias": bias, "width_ps": width, "charge_fc": charge,
                         "max_step_ps": step, "exit": status})
    return result["state"]


def bracket(run, bias, width):
    low, high = 0.0, CIRCUIT["initial_charge_fc"]
    step = CIRCUIT["step_ps"]
    while high <= CIRCUIT["max_charge_fc"]:
        status = run(bias, width, high, step)
        if status == "FLIPPED":
            break
        if status != "RECOVERED":
            return
        low, high = high, high * 2
    else:
        return
    while high - low > max(CIRCUIT["min_bracket_width_fc"], CIRCUIT["relative_bracket_width"] * low):
        center = (low + high) / 2
        status = run(bias, width, center, step)
        if status == "FLIPPED":
            high = center
        elif status == "RECOVERED":
            low = center
        else:
            return
    for charge in (low, high):
        run(bias, width, charge, CIRCUIT["refine_step_ps"])


def run_case(out, case, ngspice, xyce, deadline):
    setup_case(out, case)
    observations = []

    def run(bias, width, charge, step):
        return run_trial(out, case, ngspice, xyce, deadline, observations, bias, width, charge, step)

    for bias in ("hold", "read"):
        width = CIRCUIT["pulse_widths_ps"][0]
        baseline = run(bias, width, 0.0, CIRCUIT["step_ps"])
        if baseline == "RECOVERED" and (bias == "hold" or case["id"] in SPEC["read_pulse_cases"]):
            for width in CIRCUIT["pulse_widths_ps"]:
                bracket(run, bias, width)
    write_json(out / "trials.json", observations)
    print(case["id"], len(observations), "trials", flush=True)


def model_sources():
    return {**SPEC["planar_model_sha256"], **{f"7nm_{corner}_160803.pm": CARDS[corner] for corner in ("TT", "SS")}}


def run_campaign(out, pdk, cards, ngspice, xyce):
    solvers = {"ngspice": ngspice / "usr/bin/ngspice", "xyce": xyce}
    for name, path in solvers.items():
        if digest(path) != SPEC["solvers"][name]["binary_sha256"]:
            raise ValueError(f"Unexpected solver {name}")
    started = utcnow()
    deadline = started + timedelta(seconds=CIRCUIT["budget_seconds"])
    out.mkdir(parents=True)
    (out / "as_executed").mkdir()
    controls = (SPEC_PATH, Path(__file__), CAMPAIGN / "ngspice_ubuntu_noble.sha256")
    for path in controls:
        shutil.copyfile(path, out / "as_executed" / path.name)
    for name, sha in model_sources().items():
        source = (cards if name.startswith("7nm_") else pdk) / name
        if digest(source) != sha:
            raise ValueError(f"Model input SHA-256 mismatch for {source}")
        target = out / "models" / name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source, target)
    write_json(out / "run.json", {"controls": {path.name: digest(path) for path in controls},
                                 "solvers": {name: digest(path) for name, path in solvers.items()},
                                 "started_utc": started.isoformat(), "deadline_utc": deadline.isoformat()})
    with ThreadPoolExecutor(max_workers=CIRCUIT["workers"]) as pool:
        futures = [pool.submit(run_case, out / case["id"], case, ngspice, xyce, deadline) for case in SPEC["cases"]]
        for future in futures:
            future.result()
    write_json(out / "finished.json", {"finished_utc": utcnow().isoformat(), "cases": len(SPEC["cases"])})


def summarize_bracket(observations, bias, width):
    trials = [t for t in observations if t["bias"] == bias and t["width_ps"] == width and t["charge_fc"] > 0]
    coarse = [t for t in trials if t["max_step_ps"] == CIRCUIT["step_ps"]]
    fine = [t for t in trials if t["max_step_ps"] == CIRCUIT["refine_step_ps"]]
    lower = max((t["charge_fc"] for t in coarse if t["state"] == "RECOVERED"), default=0.0)
    upper = min((t["charge_fc"] for t in coarse if t["state"] == "FLIPPED"), default=None)
    status = "UNBRACKETED"
    if upper is not None and upper <= lower:
        status = "NONMONOTONIC"
    elif upper is not None:
        enough = upper - lower <= max(CIRCUIT["min_bracket_width_fc"], CIRCUIT["relative_bracket_width"] * lower)
        states = {(t["charge_fc"], t["state"]) for t in fine}
        status = "UNRESOLVED"
        if enough:
            status = ("BRACKETED" if states == {(lower, "RECOVERED"), (upper, "FLIPPED")} else "STEP_SENSITIVE")
    return {"bias": bias, "pulse_width_ps": width, "status": status,
            "stepped_charge_bracket_fc": [lower, upper] if upper is not None else None,
            "qualified_charge_bracket_fc": [lower, upper] if status == "BRACKETED" else None}


def derive(out):
    receipt = read_json(out / "run.json")
    for name, sha in receipt["controls"].items():
        if digest(out / "as_executed" / name) != sha or digest(CAMPAIGN / name) != sha:
            raise ValueError(f"Device control source hash mismatch for {name}")
    for name, sha in model_sources().items():
        if digest(out / "models" / name) != sha:
            raise ValueError(f"Device model hash mismatch for {name}")
    if receipt["solvers"] != {name: spec["binary_sha256"] for name, spec in SPEC["solvers"].items()}:
        raise ValueError("Unexpected solver executable hashes")
    rows = []
    for case in SPEC["cases"]:
        directory = out / case["id"]
        flags = None
        if engine(case) == "xyce":
            source = out / "models" / f"7nm_{case['corner']}_160803.pm"
            model, flags = ported_card(source, case.get("disabled_switch"))
            if (directory / "port.spice").read_text(encoding="ascii") != model:
                raise ValueError(f"Model port differs for {case['id']}")
        trials = read_json(directory / "trials.json")
        for trial in trials:
            folder = directory / trial["directory"]
            expected = deck(case, trial["bias"], trial["width_ps"], trial["charge_fc"], trial["max_step_ps"])
            if (folder / "cell.cir").read_text(encoding="ascii") != expected:
                raise ValueError(f"Circuit deck differs for {folder}")
            if (folder / "solver.command.json").is_file():
                if read_json(folder / "solver.command.json")["exit"] != trial["exit"]:
                    raise ValueError(f"Solver status conflicts for {folder}")
            trial.update(parse_trial(folder, case, trial["exit"]))
        hold, read = [next(t for t in trials if t["bias"] == bias and t["charge_fc"] == 0) for bias in ("hold", "read")]
        p_hold = p_disturb = None
        if hold["state"] == "RECOVERED":
            points = hold["measures"]
            p_hold = -case["voltage_v"] * math.fsum(points[name] for name in ("ivdd", "ivbl", "ivbr"))
            if read["state"] == "RECOVERED":
                p_disturb = read["measures"]["qbmax"] - points["qbmax"]
        biases = ("hold", "read") if case["id"] in SPEC["read_pulse_cases"] else ("hold",)
        rows.append({**case, "engine": engine(case), "model_flags": flags, "trials": len(trials),
                     "model_warnings": sum(t["model_warning"] for t in trials),
                     "unsuccessful_trials": sum(t["measures"] is None for t in trials),
                     "hold": hold["measures"], "hold_state": hold["state"], "read": read["measures"],
                     "read_state": read["state"], "hold_terminal_power_w": p_hold, "read_low_node_rise_v": p_disturb,
                     "charge_brackets": [summarize_bracket(trials, bias, width)
                                         for bias, width in product(biases, CIRCUIT["pulse_widths_ps"])]})
    return {"id": SPEC["id"], "contract_sha256": digest(SPEC_PATH), "solvers": receipt["solvers"],
            "cases": rows, "silicon_critical_charge_c": None, "field_soft_error_rate": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run", help="Execute to a new directory")
    run.add_argument("out", type=Path)
    for name in ("pdk", "cards", "ngspice", "xyce"):
        run.add_argument(f"--{name}", type=Path, required=True)
    replay = sub.add_parser("derive", help="Read a complete run without invoking a solver")
    replay.add_argument("raw", type=Path)
    mode = replay.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.action == "run":
        run_campaign(*(getattr(args, name).resolve() for name in ("out", "pdk", "cards", "ngspice", "xyce")))
        return
    result = derive(args.raw)
    if args.check:
        if result != read_json(CAMPAIGN / "device_results.json"):
            parser.error("The tracked device results differ from the preserved trials")
        print(f"Verified {sum(row['trials'] for row in result['cases'])} solver trials on {len(result['cases'])} identities")
    else:
        write_json(args.output, result)


if __name__ == "__main__":
    main()
