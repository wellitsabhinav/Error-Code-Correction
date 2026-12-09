#!/usr/bin/env python3
"""Audit the pinned ASAP7 cards and sweep isolated RVT devices in Xyce."""

import argparse
import csv
from datetime import timedelta
import math
from pathlib import Path
import re
import subprocess

from run_campaign import write_text
from research.phase3.common import digest, run_logged, utcnow, write_json


CARD_REVISION = "58d72c9d291e186a77468586ab0c43d8a21eda6a"
CARD_URL = f"https://raw.githubusercontent.com/The-OpenROAD-Project/asap7_pdk_r1p7/{CARD_REVISION}/models/hspice/"
CARDS = {
    "TT": "684708eec0f7d5960be1df6a045de811c8dd2d6b0e1ed7d0f805a3f697f262fc",
    "SS": "ae06193a1a31e72d759a852dabda5b4c02b631068a34a02731e7285fa7e7b302",
    "FF": "cdb1f67e81cbfb49cd9f570c276dcdbab860cd1f06deb1878d0e1137911c5b56",
}
SWITCHES = ("igcmod", "igbmod", "gidlmod", "shmod")
PVT = {"TT": (0.70, 25), "SS": (0.63, 100)}
FINS = (1, 2)
GATE_LENGTH_M = 20e-9


def audited_cards(directory):
    for corner, sha in CARDS.items():
        name = f"7nm_{corner}_160803.pm"
        source = directory / name
        if digest(source) != sha:
            raise ValueError(f"Model card bytes differ for {name}")
        contents = source.read_text(encoding="ascii")
        models = re.split(r"(?im)^\.model\s+(\w+)\s+\w+\s+", contents)
        by_name = dict(zip(models[1::2], models[2::2], strict=True))
        if len(by_name) != 8:
            raise ValueError(f"Missing device definitions in {name}")
        flags = {}
        for model, body in by_name.items():
            flags[model] = {switch: int(re.search(rf"(?i)\b{switch}\s*=\s*(\d+)\b", body)[1])
                            for switch in SWITCHES}
        yield corner, contents, dict(url=CARD_URL + name, sha256=sha, model_switches=flags)


def xyce_card(contents):
    # Xyce level 107 selects the same BSIM-CMG version designated by the HSPICE card.
    revised, levels = re.subn(r"(?i)\blevel\s*=\s*72\b", "level=107", contents)
    revised, versions = re.subn(r"(?i)\bversion\s*=\s*107\b", "", revised)
    if (levels, versions) != (8, 8):
        raise ValueError("Expected one HSPICE level/version tag per model")
    return revised


def sweep_deck(model, fins, supply, temperature):
    return (
        "GREENS isolated ASAP7 device DC sweep\n.include ../model.cir\n"
        f".OPTIONS DEVICE TEMP={temperature}\n"
        f"VD d 0 {supply:g}\nVG g 0 0\n"
        f"Mfin d g 0 0 {model} L={GATE_LENGTH_M:g} NFIN={fins}\n"
        f".DC VG 0 {supply:g} {supply / 2:g}\n"
        ".PRINT DC FORMAT=CSV PRECISION=15 V(g) I(VG) I(VD) N(Mfin:IGIDL)\n.END\n"
    )


def read_points(path, supply):
    rows = []
    with path.open(encoding="utf-8", newline="") as stream:
        table = csv.DictReader(stream)
        for row in table:
            if row.get("I(VG)") is None:
                continue
            points = {key: float(row[key]) for key in ("V(G)", "I(VG)", "I(VD)", "N(MFIN:IGIDL)")}
            if not all(math.isfinite(value) for value in points.values()):
                raise ValueError("Non-finite device output")
            rows.append(dict(gate_v=points["V(G)"], gate_into_device_a=-points["I(VG)"],
                             drain_into_device_a=-points["I(VD)"],
                             model_gidl_a=points["N(MFIN:IGIDL)"]))
    expected = (0, supply / 2, supply)
    if len(rows) != len(expected) or any(not math.isclose(row["gate_v"], gate, abs_tol=1e-12)
                                        for row, gate in zip(rows, expected)):
        raise ValueError("Incomplete or mismatched gate-voltage sweep")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--xyce", type=Path, help="Installed or portable Xyce executable")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    cards = list(audited_cards(args.cards))
    records = {corner: audit for corner, _, audit in cards}
    write_json(output / "model_audit.json", records)
    if args.xyce is None:
        print("Verified compact-model switch settings", flush=True)
        return 0

    xyce = args.xyce.resolve()
    version = subprocess.check_output([str(xyce), "-v"], text=True, timeout=10).strip()
    start = utcnow()
    deadline = start + timedelta(seconds=180)
    write_json(output / "manifest.json", {
        "started_utc": start.isoformat(), "deadline_utc": deadline.isoformat(),
        "simulator": version, "simulator_sha256": digest(xyce), "runner_sha256": digest(Path(__file__)),
        "cards": records, "fin_counts": FINS, "gate_length_m": GATE_LENGTH_M,
        "voltage_and_temperature": PVT, "gate_bias_fraction": [0, 0.5, 1],
        "model_port": "Select Xyce BSIM-CMG level 107 and remove the redundant HSPICE version tag.",
        "boundary": "Isolated predictive device. Source and substrate referenced to zero.",
    })
    results = []
    for corner, contents, _ in cards:
        if corner not in PVT:
            continue
        voltage, temperature = PVT[corner]
        parent = output / corner
        parent.mkdir()
        write_text(parent / "model.cir", xyce_card(contents))
        for model, polarity in (("nmos_rvt", 1), ("pmos_rvt", -1)):
            for fins in FINS:
                case = parent / f"{model}_{fins}"
                case.mkdir()
                supply = voltage * polarity
                deck = case / "sweep.cir"
                write_text(deck, sweep_deck(model, fins, supply, temperature))
                budget = min(18, int((deadline - utcnow()).total_seconds()))
                code = None
                points = None
                status = "BUDGET_EXHAUSTED"
                log = case / "solver.log"
                if budget > 0:
                    code = run_logged([str(xyce), deck.name], log, budget, cwd=case)
                    status = "SOLVER_FAILED"
                    if code == 0:
                        try:
                            points = read_points(case / "sweep.cir.csv", supply)
                            warnings = "warning" in log.read_text(encoding="utf-8", errors="replace").lower()
                            status = "MODEL_PORT_WARNING" if warnings else "DEVICE_MODEL_ESTIMATE"
                        except (OSError, ValueError, KeyError) as exc:
                            status = "INVALID_SOLVER_OUTPUT"
                            write_text(case / "validation.log", str(exc) + "\n")
                results.append(dict(corner=corner, temperature_c=temperature, model=model, fins=fins,
                                    drain_v=supply, exit_code=code, status=status, points=points,
                                    artifacts={path.name: digest(path) for path in sorted(case.iterdir())
                                               if path.is_file()}))
    write_json(output / "sweeps.json", results)
    print(f"Calculated {sum(row['points'] is not None for row in results)} of {len(results)} device sweeps")
    return int(any(row["points"] is None for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
