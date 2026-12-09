#!/usr/bin/env python3
"""Plot the replayed operation-energy differences and the hold-pulse brackets."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from measure_workload import CAMPAIGN, read_json


ENERGY_LABELS = {
    ("asap7", "nominal"): "ASAP7 TT", ("asap7", "ss_fixed_tt_rc"): "ASAP7 SS, TT RC",
    ("ihp-sg13g2", "nominal"): "IHP SG13G2", ("sky130hd", "nominal"): "SKY130HD",
    ("gf180", "nominal"): "GF180MCU (diagnostic)",
}
CELL_LABELS = {
    "asap7_tt": "ASAP7 TT", "asap7_tt_low_voltage": "ASAP7 TT, 0.63 V",
    "asap7_tt_hot": "ASAP7 TT, 100 °C", "asap7_ss_hot_low_voltage": "ASAP7 SS, 0.63 V, 100 °C",
    "asap7_tt_pulldown_1fin": "ASAP7 TT, 1-fin pull-down",
    "asap7_tt_extra_capacitance": "ASAP7 TT, +0.5 fF per node",
    "asap7_tt_gate_channel_disabled": "ASAP7 TT, gate channel off",
    "asap7_tt_gidl_disabled": "ASAP7 TT, GIDL off",
    "sky130_tt": "SKY130 TT", "open_node_gf180_native_wsl_r1": "GF180 typical, native WSL",
}


def plot_power(axis, records):
    y = list(range(len(ENERGY_LABELS)))
    lookup = {(case["platform"], case["replay_corner"], case["architecture"]): case for case in records}
    for dx, key, label, tint, marker in (
        (-0.24, "encode", "Encode", "#17446e", "o"),
        (-0.08, "decode_clean", "Clean decode", "#327860", "s"),
        (0.08, "decode_correct", "1-bit correction", "#a55618", "^"),
        (0.24, "decode_detect", "2-bit detection", "#804c7f", "D"),
    ):
        values = []
        for platform, corner in ENERGY_LABELS:
            energies = [lookup[platform, corner, name]["windows"][key]["operation_energy_j"]
                        for name in ("extended_hamming", "hsiao")]
            values.append(100 * (energies[1]["total"] / energies[0]["total"] - 1) if all(energies) else None)
        axis.scatter(values, [i + dx for i in y], label=label, color=tint, marker=marker, s=31, zorder=3)
    axis.set_yticks(y, ENERGY_LABELS.values())
    axis.set_xlabel("Energy change with Hsiao (%)")
    axis.set_title("A. Post-route workload energy", loc="left", weight="semibold")
    axis.axvline(0, color="#595959", lw=1, zorder=2)
    axis.legend(loc="upper left", bbox_to_anchor=(0, -0.18), ncol=2, frameon=False)
    axis.invert_yaxis()
    axis.grid(axis="x", color="#d9dfe2", linewidth=0.65)


def plot_storage(axis, rows):
    for width, color, symbol, offset in ((50, "#17446e", "o", -0.12), (200, "#a55618", "s", 0.12)):
        reported = False
        for y, row in enumerate(rows):
            observation = next(t for t in row["charge_brackets"] if t["bias"] == "hold" and t["pulse_width_ps"] == width)
            interval = observation["qualified_charge_bracket_fc"]
            if interval is None:
                continue
            left, right = interval
            mid = (left + right) / 2
            axis.errorbar(mid, y + offset, xerr=[[mid - left], [right - mid]], color=color, fmt=symbol,
                          markersize=4, capsize=2, label=f"{width} ps" if not reported else None, zorder=3)
            reported = True
    axis.set_yticks(range(len(rows)), [CELL_LABELS[row["id"]] for row in rows])
    axis.set_xscale("log")
    axis.set_xlabel("Injected charge in verified hold bracket (fC)")
    axis.set_title("B. Schematic storage-node response", loc="left", weight="semibold")
    axis.legend(loc="upper left", bbox_to_anchor=(0, -0.18), ncol=2, frameon=False)
    axis.invert_yaxis()
    axis.grid(axis="x", which="both", color="#d9dfe2", linewidth=0.65)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Path with .svg or .png suffix")
    args = parser.parse_args()
    if args.output.suffix not in (".svg", ".png"):
        parser.error("Choose an SVG or PNG destination")
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9,
                         "svg.hashsalt": "open-node-study", "svg.fonttype": "none"})
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.4), layout="constrained")
    figure.get_layout_engine().set(wspace=0.13)
    plot_power(axes[0], read_json(CAMPAIGN / "workload_results.json")["cases"])
    cases = [case for case in read_json(CAMPAIGN / "device_results.json")["cases"] if case["id"] != "gf180_typical"]
    gf180 = read_json(CAMPAIGN / "gf180_storage_retry_results.json")
    cases.append({**gf180["case"], "charge_brackets": gf180["charge_brackets"]})
    plot_storage(axes[1], cases)
    for axis in axes:
        axis.spines[["top", "right"]].set_visible(False)
        axis.tick_params(axis="y", length=0, pad=6)
        axis.set_axisbelow(True)
    figure.savefig(args.output, dpi=180, metadata={"Date": None})
    if args.output.suffix == ".svg":
        svg = args.output.read_text(encoding="utf-8")
        args.output.write_text("".join(line.rstrip() + "\n" for line in svg.splitlines()),
                               encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
