"""Extract conditional leakage tables, logic functions and nominal pin loads."""

import ast
from functools import lru_cache
import itertools
import json
from pathlib import Path
import re
import sys


def groups(source, kind):
    header = re.compile(rf"(?m)^\s*{kind}\s*\(\s*([^()]*)\)\s*\{{")
    tokens = re.compile(r'"(?:\\.|[^"\\])*"|/\*.*?\*/|[{}]', re.DOTALL)
    for match in header.finditer(source):
        depth = 1
        for token in tokens.finditer(source, match.end()):
            depth += (token[0] == "{") - (token[0] == "}")
            if depth == 0:
                yield match[1].strip().strip('"'), source[match.end():token.start()]
                break
        else:
            raise ValueError(f"Unterminated Liberty group: {kind} {match[1]}")


def attribute(source, name):
    match = re.search(rf"(?m)^\s*{name}\s*:\s*([^;]+);", source)
    return match[1].strip().strip('"') if match else None


@lru_cache(maxsize=None)
def expression(source):
    # Unsupported syntax in the pinned tables fails qualification.
    translated = source.translate(str.maketrans({"!": "~", "*": "&", "+": "|"}))
    return ast.parse(translated, mode="eval").body


def evaluate(node, values, mask=1):
    if isinstance(node, ast.Name):
        return values[node.id]
    if isinstance(node, ast.Constant) and node.value in (0, 1):
        return mask if node.value else 0
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
        return mask ^ evaluate(node.operand, values, mask)
    if isinstance(node, ast.BinOp):
        left, right = evaluate(node.left, values, mask), evaluate(node.right, values, mask)
        if isinstance(node.op, ast.BitAnd):
            return left & right
        if isinstance(node.op, ast.BitOr):
            return left | right
        if isinstance(node.op, ast.BitXor):
            return left ^ right
    raise ValueError(f"Unsupported Liberty logic: {ast.dump(node)}")


def units(contents):
    leakage = attribute(contents, "leakage_power_unit")
    match = re.fullmatch(r"([0-9.]+)([munp]?W)", leakage or "")
    cap = re.search(r'capacitive_load_unit\s*\(\s*([0-9.]+)\s*,\s*"?(\w+)"?\s*\)', contents)
    if match is None or cap is None:
        raise ValueError("Missing Liberty leakage or capacitance units")
    watts = float(match[1]) * {"W": 1, "mW": 1e-3, "uW": 1e-6, "nW": 1e-9, "pW": 1e-12}[match[2]]
    pf = float(cap[1]) * {"pf": 1, "ff": 0.001}[cap[2].lower()]
    return {"table_leakage_unit": leakage, "watts_per_unit": watts, "pf_per_cap_unit": pf}


def extract(contents):
    scale = units(contents)
    cells = {}
    for name, cell in groups(contents, "cell"):
        default = attribute(cell, "cell_leakage_power")
        cells[name] = {
            "sequential": bool(re.search(r"(?m)^\s*(ff|latch)\s*\(", cell)),
            "internal_power_tables": len(re.findall(r"(?m)^\s*internal_power\s*\(", cell)),
            "default_leakage_w": (float(default) * scale["watts_per_unit"] if default else None),
            "leakage": [
                {"when": attribute(leakage, "when"), "rail": attribute(leakage, "related_pg_pin"),
                 "table_value": float(attribute(leakage, "value"))}
                for _, leakage in groups(cell, "leakage_power")
            ],
            "pins": {},
        }
        for pin, body in groups(cell, "pin"):
            capacitance = attribute(body, "capacitance")
            cells[name]["pins"][pin] = {
                "direction": attribute(body, "direction"), "function": attribute(body, "function"),
                "cap_pf": float(capacitance) * scale["pf_per_cap_unit"] if capacitance else None,
            }
    if not cells:
        raise ValueError("No cells found in the pinned Liberty")
    return {"units": scale, "cells": cells}


def leakage_value(cell, values, watts_per_unit):
    """Return a whole-cell value only for exactly one resolving unscoped row."""
    if any(row["rail"] is not None for row in cell["leakage"]):
        raise ValueError("Rail-specific leakage requires separate qualification")
    defaults = [row for row in cell["leakage"] if row["when"] is None]
    matching = [row for row in cell["leakage"]
                if row["when"] is not None and evaluate(expression(row["when"]), values)]
    if len(defaults) > 1 or len(matching) > 1 or not (matching or defaults):
        raise ValueError("Missing or overlapping Liberty leakage condition")
    return (matching or defaults)[0]["table_value"] * watts_per_unit


def truth_table(cell, output):
    inputs = tuple(pin for pin, info in cell["pins"].items() if info["direction"] == "input")
    fn = expression(cell["pins"][output]["function"])
    table = {state: evaluate(fn, dict(zip(inputs, state)))
             for state in itertools.product((0, 1), repeat=len(inputs))}
    return inputs, table


def self_check():
    assert evaluate(expression("!(A&B) ^ C"), {"A": 1, "B": 1, "C": 1}) == 1
    scale = 1e-9
    conditional = {"when": "A & !B", "rail": None, "table_value": 0.7}
    default = {"when": None, "rail": None, "table_value": 0.3}
    assert leakage_value({"leakage": [conditional, default]}, {"A": 1, "B": 0}, scale) == 0.7 * scale
    assert leakage_value({"leakage": [conditional, default]}, {"A": 0, "B": 0}, scale) == 0.3 * scale
    for rows in ([], [conditional, conditional], [conditional | {"rail": "VPWR"}]):
        try:
            leakage_value({"leakage": rows}, {"A": 1, "B": 0}, scale)
        except ValueError:
            pass
        else:
            raise AssertionError("An unresolved leakage condition was accepted")


if __name__ == "__main__":
    self_check()
    lib, output = map(Path, sys.argv[1:])
    output.write_text(json.dumps(extract(lib.read_text(encoding="ascii")), sort_keys=True) + "\n",
                      encoding="utf-8", newline="\n")
