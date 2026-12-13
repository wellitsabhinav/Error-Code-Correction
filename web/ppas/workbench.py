#!/usr/bin/env python3
"""Bind SRAM macro views and record scoped OpenSTA and Yosys runs."""

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

PORTS = ("1RW", "1R1W", "2RW")
SYMBOL = re.compile(r"[A-Za-z_][A-Za-z_0-9$]*\Z")
FLOAT = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?"
SUFFIXES = {"liberty": ".lib", "lef": ".lef", "gds": ".gds", "spec": ".json", "netlist": ".v",
            "rtl": ".sv", "sdc": ".sdc", "spef": ".spef"}


def digest(path):
    with path.open("rb") as file:
        value = hashlib.sha256()
        for block in iter(lambda: file.read(1024 * 1024), b""):
            value.update(block)
        return value.hexdigest()


def lef_size(path, name):
    text = path.read_text(encoding="utf-8")
    declaration = re.search(rf"(?ms)^\s*MACRO\s+{re.escape(name)}\s*$\s*(.*?)^\s*END\s+{re.escape(name)}\s*$", text)
    size = re.search(rf"\bSIZE\s+({FLOAT})\s+BY\s+({FLOAT})\s*;", declaration[1]) if declaration else None
    if not size:
        raise ValueError(f"No LEF footprint for macro {name}")
    dimensions = tuple(map(float, size.groups()))
    if not all(math.isfinite(value) and value > 0 for value in dimensions):
        raise ValueError("LEF footprint dimensions must be positive and finite")
    return dimensions


def macro_metadata(spec, lef, liberty):
    fields = ("id", "label", "stack", "cell", "ports")
    if not all(isinstance(spec.get(field), str) and spec[field].strip() for field in fields):
        raise ValueError("Declare macro id, label, stack, LEF/Liberty cell name and ports")
    if spec["ports"] not in PORTS or not all(type(spec.get(field)) is int and spec[field] > 0 for field in ("depth", "width")):
        raise ValueError("Declare a supported port contract and positive integer depth and width")
    width, height = lef_size(lef, spec["cell"])
    cell = re.compile(rf"\bcell\s*\(\s*\"?{re.escape(spec['cell'])}\"?\s*\)")
    for path in liberty:
        if not cell.search(path.read_text(encoding="utf-8")):
            raise ValueError(f"Liberty cell differs from LEF macro in {path.name}")
    return {**{key: spec[key] for key in (*fields, "depth", "width")}, "widthUm": width, "heightUm": height}


def stage(out, sources):
    out = out.resolve()
    records = {}
    for role, files in sources.items():
        records[role] = []
        for index, path in enumerate(files):
            path = Path(path).resolve(strict=True)
            name = f"{role}_{index}{SUFFIXES[role]}"
            dest = out / name
            shutil.copyfile(path, dest)
            records[role].append({"file": name, "sourceName": path.name, "sha256": digest(dest)})
    return records


def filenames(inputs, role):
    return [item["file"] for item in inputs[role]]


def bind_macro(args, out):
    source = {"spec": [args.spec], "lef": [args.lef], "liberty": args.liberty, "gds": [args.gds] if args.gds else []}
    inputs = stage(out, source)
    spec = json.loads((out / filenames(inputs, "spec")[0]).read_text(encoding="utf-8"))
    macro = macro_metadata(spec, out / filenames(inputs, "lef")[0], [out / name for name in filenames(inputs, "liberty")])
    return {"status": "VIEWS_BOUND", "macro": macro, "inputs": inputs,
            "scope": "LEF geometry and matching Liberty cell names. Port and memory semantics are source-declared."}


def engine_args(args, out):
    if not args.wsl:
        return [args.tool]
    command = ["wsl", "-d", args.wsl, "--cd", out.as_posix(), "--"]
    if args.wsl_library_path:
        command.extend(("env", f"LD_LIBRARY_PATH={args.wsl_library_path}"))
    return [*command, args.tool]


def execute(args, out, command, script, entry, version_flags):
    (out / entry).write_text(script, encoding="utf-8", newline="\n")
    log = out / "tool.log"
    tool = {"name": args.tool, "version": None}
    code = None
    attempted = "COMPLETED"
    try:
        version = subprocess.run([*command, *version_flags], cwd=out, capture_output=True, timeout=20)
        if version.returncode == 0:
            tool["version"] = version.stdout.decode("utf-8", errors="replace").replace("\x00", "").strip()
        invocation = ["-exit", entry] if args.kind == "timing" else ["-Q", "-T", "-s", entry]
        with log.open("wb") as output:
            code = subprocess.run([*command, *invocation], cwd=out, stdout=output,
                                  stderr=subprocess.STDOUT, timeout=args.timeout).returncode
    except subprocess.TimeoutExpired:
        attempted = "TIMEOUT"
    except OSError as exc:
        attempted = "TOOL_UNAVAILABLE"
        log.write_text(str(exc), encoding="utf-8")
    text = log.read_text(encoding="utf-8", errors="replace").replace("\x00", "") if log.exists() else ""
    return attempted, code, text, {"tool": tool, "returnCode": code, "timeoutSeconds": args.timeout,
                                   "scriptSha256": digest(out / entry), "logSha256": digest(log) if log.exists() else None}


def timing_report(text):
    def slack(kind):
        block = re.search(rf"(?ms)^GREENS_{kind}[ \t]*\n(.*?)(?=^GREENS_|\Z)", text)
        if not block:
            return None
        values = re.findall(rf"(?m)^\s*({FLOAT})\s+slack\s+\((?:MET|VIOLATED)\)\s*$", block[1])
        return min((value for value in map(float, values) if math.isfinite(value)), default=None)

    def count(kind):
        match = re.search(rf"^GREENS_{kind}_VIOLATIONS (\d+)\s*$", text, re.M)
        return int(match[1]) if match else None

    return {"setupWnsNs": slack("SETUP"), "holdWnsNs": slack("HOLD"),
            "setupViolations": count("SETUP"), "holdViolations": count("HOLD")}


def run_timing(args, out):
    inputs = stage(out, {"liberty": args.liberty, "netlist": [args.netlist], "sdc": [args.sdc], "spef": [args.spef]})
    lines = [f"read_liberty {name}" for name in filenames(inputs, "liberty")]
    lines.extend([f"read_verilog {filenames(inputs, 'netlist')[0]}", f"link_design {{{args.top}}}",
                  f"read_sdc {filenames(inputs, 'sdc')[0]}", f"read_spef {filenames(inputs, 'spef')[0]}"])
    # Command output is forced to ns. Both path searches must have endpoints.
    lines.extend([
        "set_cmd_units -time ns", "check_setup -verbose",
        'puts "GREENS_CLOCKS [llength [get_clocks *]]"',
        'puts "GREENS_SETUP_PATHS [llength [find_timing_paths -path_delay max]]"',
        'puts "GREENS_HOLD_PATHS [llength [find_timing_paths -path_delay min]]"',
        'puts "GREENS_SETUP"', "report_checks -path_delay max -sort_by_slack -digits 9",
        'puts "GREENS_HOLD"', "report_checks -path_delay min -sort_by_slack -digits 9",
        'puts "GREENS_TIMING_COMPLETE"',
        'if {[llength [info commands sta::endpoint_violation_count]]} {',
        '    puts "GREENS_SETUP_VIOLATIONS [sta::endpoint_violation_count max]"',
        '    puts "GREENS_HOLD_VIOLATIONS [sta::endpoint_violation_count min]"',
        '}',
    ])
    attempt, code, text, evidence = execute(args, out, engine_args(args, out), "\n".join(lines) + "\n", "run.tcl", ["-version"])
    metrics = timing_report(text)
    coverage = {}
    for key, marker in (("clocks", "CLOCKS"), ("setupPaths", "SETUP_PATHS"), ("holdPaths", "HOLD_PATHS")):
        match = re.search(rf"(?m)^GREENS_{marker} (\d+)\s*$", text)
        coverage[key] = int(match[1]) if match else None
    complete = (code == 0 and "GREENS_TIMING_COMPLETE" in text and not re.search(r"(?im)^\s*(Error|Warning):", text)
                and all(coverage.values())
                and all(metrics[key] is not None for key in ("setupWnsNs", "holdWnsNs")))
    passes = (complete and metrics["setupWnsNs"] >= 0 and metrics["holdWnsNs"] >= 0
              and metrics["setupViolations"] in (0, None) and metrics["holdViolations"] in (0, None))
    status = ("CLOSED" if passes else "TIMING_FAILED" if complete else "INCOMPLETE") if attempt == "COMPLETED" else attempt
    return {"status": status, "inputs": inputs, "condition": args.condition, "metrics": metrics, "coverage": coverage, **evidence,
            "scope": "Extracted setup and hold in the supplied Liberty, SDC and SPEF. Route, activity and signoff are separate checks."}


def run_formal(args, out):
    inputs = stage(out, {"rtl": args.rtl})
    read = "read_verilog -formal -sv " + " ".join(filenames(inputs, "rtl"))
    # Compile only this harness, reject a vacuous empty assertion population, and retain a failing trace.
    depth = f" -seq {args.depth}" if args.depth else ""
    parameters = " ".join(f"-chparam {name} {value}" for name, value in args.param)
    lines = [read, f"hierarchy -check -top {args.top} {parameters}".rstrip(), f"prep -top {args.top} -flatten", "memory_map", "opt",
             "select -assert-any t:$assert", "select -assert-none t:$assume",
             f"sat -verify -set-def-inputs -prove-asserts -show-inputs -show-outputs -dump_vcd counterexample.vcd -timeout {args.timeout}{depth}"]
    attempt, code, text, evidence = execute(args, out, engine_args(args, out), "\n".join(lines) + "\n", "run.ys", ["-V"])
    witness = out / "counterexample.vcd"
    status = ("PROVED" if code == 0 and "SUCCESS!" in text else
              "COUNTEREXAMPLE" if witness.is_file() and "FAIL!" in text else "INCOMPLETE") if attempt == "COMPLETED" else attempt
    return {"status": status, "inputs": inputs, "depth": args.depth or None, "parameters": dict(args.param), **evidence,
            "counterexampleSha256": digest(witness) if witness.is_file() else None,
            "scope": "Bounded SAT at the declared depth." if args.depth else "Combinational SAT for the assertions in the supplied top."}


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="kind", required=True)
    macro = commands.add_parser("macro", help="Bind a declared SRAM macro to its views")
    macro.add_argument("--spec", required=True)
    macro.add_argument("--lef", required=True)
    macro.add_argument("--liberty", action="append", required=True)
    macro.add_argument("--gds")
    timing = commands.add_parser("timing", help="Run OpenSTA for the supplied extracted implementation")
    timing.add_argument("--liberty", action="append", required=True)
    timing.add_argument("--condition", help="Record the declared PVT, RC and operating condition of these inputs")
    for name in ("netlist", "sdc", "spef"):
        timing.add_argument(f"--{name}", required=True)
    formal = commands.add_parser("formal", help="Run Yosys SAT on the supplied proof harness")
    formal.add_argument("--rtl", action="append", required=True)
    formal.add_argument("--depth", type=int, default=0, help="Bounded SAT cycles, or zero for combinational")
    formal.add_argument("--param", action="append", type=formal_parameter, default=[], help="Set an integer top parameter NAME=VALUE")
    for command, tool in ((timing, "sta"), (formal, "yosys")):
        command.add_argument("--top", required=True)
        command.add_argument("--tool", default=tool)
        command.add_argument("--timeout", type=int, default=60)
        command.add_argument("--wsl", help="Run in a named WSL distro")
        command.add_argument("--wsl-library-path", help="Scoped shared library path in the selected WSL distro")
    for command in (macro, timing, formal):
        command.add_argument("--out", type=Path, required=True, help="A new receipt directory")
    return cli


def formal_parameter(text):
    name, _, value = text.partition("=")
    if not SYMBOL.fullmatch(name) or not value.isascii() or not value.isdecimal():
        raise argparse.ArgumentTypeError("Use NAME=VALUE with a nonnegative integer value")
    return name, int(value)


def main():
    cli = parser()
    args = cli.parse_args()
    if args.kind in ("timing", "formal") and (not SYMBOL.fullmatch(args.top) or args.timeout < 1):
        cli.error("Use a simple Verilog top identifier and a positive timeout")
    if args.kind == "formal" and args.depth < 0:
        cli.error("Proof depth must be nonnegative")
    out = args.out.resolve()
    try:
        out.mkdir(parents=True)
    except OSError as exc:
        cli.error(str(exc))
    try:
        action = {"macro": bind_macro, "timing": run_timing, "formal": run_formal}[args.kind]
        result = action(args, out)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        result = {"status": "INCOMPLETE", "error": str(exc)}
    result = {"workbench": 1, "kind": args.kind, "top": getattr(args, "top", None), **result}
    receipt = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    (out / "receipt.json").write_text(receipt, encoding="utf-8", newline="\n")
    print(receipt, end="")
    return 0 if result["status"] in {"VIEWS_BOUND", "CLOSED", "PROVED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
