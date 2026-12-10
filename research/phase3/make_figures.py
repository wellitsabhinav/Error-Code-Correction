"""Draw vector figures from the admitted Phase III tables."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import PercentFormatter

from common import CAMPAIGN, digest, write_json

INK = "#17242d"
PLUM = "#773b65"
BLUE = "#215f83"
GREEN = "#19706a"
SLATE = "#5a6971"
ORANGE = "#aa5930"

matplotlib.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
    "axes.labelcolor": INK, "text.color": INK, "xtick.color": INK, "ytick.color": INK,
    "axes.edgecolor": "#9aa8b2", "grid.color": "#d9e2e8", "svg.hashsalt": "greens-phase3",
    "svg.fonttype": "none",
})


def read(directory, name):
    with (directory / (name + ".csv")).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def save(fig, out, name, preview):
    vector = out / (name + ".svg")
    fig.savefig(vector, format="svg", metadata={"Date": None, "Creator": "GREENS Phase III"},
                bbox_inches="tight", pad_inches=0.15)
    normalized = "\n".join(line.rstrip() for line in vector.read_text(encoding="utf-8").splitlines())
    vector.write_text(normalized + "\n", encoding="utf-8", newline="\n")
    if preview is not None:
        preview.mkdir(parents=True, exist_ok=True)
        fig.savefig(preview / (name + ".png"), dpi=155, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


def axis(ax, x, y):
    ax.set(xlabel=x, ylabel=y)
    ax.grid(alpha=0.8, zorder=0)
    ax.set_axisbelow(True)


def physical_screening(results, out, preview):
    frontier = read(results, "pareto_frontier")
    graph = {x["candidate_id"]: x for x in read(results, "graph_features")}
    if not frontier or not any(row["candidate_id"] in graph for row in frontier):
        return
    labels = {"secded_comb": ("Extended Hamming", (-6, 9), "right")}
    for row in read(results, "joint_vs_sequential"):
        if row["strategy"] == "J1":
            labels[row["candidate_id"]] = ("Joint finalist", (0, -32), "center")
    for row in read(results, "candidate_registry"):
        if row.get("control") == "output_retiming":
            labels[row["candidate_id"]] = ("Retimed Hsiao", (6, 7), "left")
    fig, panels = plt.subplots(1, 3, figsize=(12.1, 3.85), layout="constrained")
    fig.suptitle("100 MHz concurrent SECDED on SKY130HD", fontsize=14, fontweight="bold", x=0.05, ha="left")
    coefficients = {
        0: ("matrix_weight", "Matrix ones", "area_um2", "Routed cell area (µm²)"),
        1: ("graph_xor_count", "RTL parity and syndrome XORs", "energy_pj", "Method B energy (pJ/pair)"),
        2: ("area_um2", "Routed cell area (µm²)", "energy_pj", "Method B energy (pJ/pair)"),
    }
    matrix = {row["code_id"]: row for row in read(results, "matrix_properties")}
    weights = {int(matrix[graph[row["candidate_id"]]["code_id"]]["matrix_weight"])
               for row in frontier if row["candidate_id"] in graph}
    all_x = [float(row["area_um2"]) for row in frontier]
    all_y = [float(row["energy_pj"]) for row in frontier]
    for index, ax in enumerate(panels):
        x_field, x_label, y_field, y_label = coefficients[index]
        axis(ax, x_label, y_label)
        for row in frontier:
            ident = row["candidate_id"]
            if index < 2 and ident not in graph:
                continue
            if index == 0:
                x = float(matrix[graph[ident]["code_id"]][x_field])
            elif index == 1:
                x = float(graph[ident][x_field])
            else:
                x = float(row[x_field])
            y = float(row[y_field])
            prime = row["pareto_efficient"] == "True"
            ax.scatter(x, y, color=GREEN if prime else SLATE, marker="D" if prime else "o",
                       edgecolor="white", linewidth=0.65, s=55, zorder=3)
            if index == 2 and ident in labels:
                name, offset, alignment = labels[ident]
                connector = {"arrowstyle": "-", "color": SLATE, "lw": 0.6} if alignment == "center" else None
                ax.annotate(name, (x, y), xytext=offset, textcoords="offset points", ha=alignment, fontsize=8,
                            arrowprops=connector)
        if index == 0 and len(weights) == 1:
            ax.set_xticks(sorted(weights))
        if index == 2:
            ax.set_xlim(min(all_x) - (max(all_x) - min(all_x)) * 0.12,
                        max(all_x) + (max(all_x) - min(all_x)) * 0.05)
            ax.set_ylim(min(all_y) - (max(all_y) - min(all_y)) * 0.14,
                        max(all_y) + (max(all_y) - min(all_y)) * 0.2)
            ax.scatter([], [], color=GREEN, marker="D", label="Area, energy and setup frontier")
            ax.legend(loc="upper left", frameon=False, labelcolor=SLATE, fontsize=8)
    save(fig, out, "routed_screening_and_pareto", preview)


def strategy(results, out, preview):
    rows = read(results, "joint_vs_sequential")
    available = [row for row in rows if row["routed_energy_pj"]]
    if len(available) < 2:
        return
    history = read(results, "optimization_history")
    synth = {row["candidate_id"]: row for row in read(results, "synthesis_results")
             if row.get("physical_mode") == "synth" and row.get("mapped_area_um2")}
    fig, (left, right) = plt.subplots(1, 2, figsize=(8.8, 3.9), layout="constrained")
    fig.suptitle("Equal-budget optimization", fontsize=14, fontweight="bold", x=0.06, ha="left")
    palette = {"S1": BLUE, "S2": ORANGE, "J1": GREEN, "random": PLUM}
    for row in available:
        label = row["strategy"]
        work = [float(synth[k["candidate_id"]]["mapped_area_um2"]) for k in history
                if k["strategy"] == label and k["phase"] == "mapped" and k["candidate_id"] in synth]
        if work:
            left.plot(range(1, len(work) + 1), [min(work[:i]) for i in range(1, len(work) + 1)],
                      marker="o", linewidth=1.5, ms=4.5, color=palette[label], label=label)
    axis(left, "Logical synthesis evaluations", "Best mapped area (µm²)")
    left.set_xticks(range(1, 6))
    left.legend(loc="best", frameon=False)
    energy = [float(row["routed_energy_pj"]) for row in available]
    names = [row["strategy"] for row in available]
    bars = right.bar(names, energy, color=[palette[name] for name in names], width=0.62, zorder=2)
    right.bar_label(bars, fmt="%.2f", fontsize=9, padding=2)
    right.set_ylim(0, max(energy) * 1.18)
    axis(right, "One finalist per strategy", "Method B energy (pJ/pair)")
    save(fig, out, "optimization_budget", preview)


def robustness(results, out, preview):
    rows = read(results, "held_out_validation")
    for study, name in (("initial optimization", "held_out_effects"), ("same-code output retiming", "retiming_effects")):
        eligible = [row for row in rows if row.get("energy_improvement_pct") and row.get("study") == study]
        if not eligible:
            continue
        cases = ("uniform", "read_dominated", "write_dominated", "bursty")
        seeds = sorted({int(row["seed"]) for row in eligible})
        fig, ax = plt.subplots(figsize=(7.9, 4), layout="constrained")
        heading = "Held-out energy from " + study
        fig.suptitle(heading, fontsize=13, fontweight="bold", x=0.06, ha="left")
        for seed, c in zip(seeds, (BLUE, GREEN, PLUM)):
            values = {r["workload"]: float(r["energy_improvement_pct"]) for r in eligible if int(r["seed"]) == seed}
            ax.plot([i for i, case in enumerate(cases) if case in values], [values[case] for case in cases if case in values],
                    marker="D", lw=1.4, label=f"Physical seed {seed}", color=c)
        ax.axhline(0, color=INK, linewidth=0.9)
        ax.axhline(5, color=SLATE, linewidth=0.9, linestyle="--", label="5% threshold")
        ax.set_xticks(range(len(cases)), ["Uniform control", "Unseen random", "Unseen correlated", "Unseen low-HD"])
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=100))
        axis(ax, "Concurrent trace class", "Method B energy reduction")
        ax.legend(frameon=False, loc="best", fontsize=8)
        save(fig, out, name, preview)


def ablation(results, out, preview):
    rows = [r for r in read(results, "ablation_results") if r.get("energy_improvement_pct")]
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(8.2, 0.42 * len(rows) + 1.8), layout="constrained")
    fig.suptitle("Paired architecture and search controls", fontsize=13, fontweight="bold", x=0.055, ha="left")
    bars = []
    for number, row in enumerate(rows):
        energy = float(row["energy_improvement_pct"])
        area = float(row["area_improvement_pct"])
        bars.append(ax.scatter(energy, number - 0.12, color=GREEN, marker="o", zorder=3, s=40))
        bars.append(ax.scatter(area, number + 0.12, color=BLUE, marker="D", zorder=3, s=37))
    labels = [r["ablation"].replace("_", " ").capitalize().replace("xor", "XOR") for r in rows]
    ax.set_yticks(range(len(rows)), labels)
    ax.invert_yaxis()
    ax.axvline(0, color=INK, lw=0.9)
    ax.xaxis.set_major_formatter(PercentFormatter(xmax=100))
    ax.legend(bars[:2], ["Method B energy", "Routed cell area"], frameon=False, loc="best")
    axis(ax, "Reduction relative to the matched control", "")
    save(fig, out, "paired_ablation", preview)


def lifecycle(results, out, preview):
    cohort = {r["physical_identity"] for r in read(results, "pareto_frontier")}
    eligible = [r for r in read(results, "lifecycle_carbon") if r["profile"] == "nominal" and
                r["workload"] == "uniform" and r["model"] == "allocated" and r["physical_identity"] in cohort]
    if len(eligible) < 2:
        return
    fig, ax = plt.subplots(figsize=(6.9, 4.1), layout="constrained")
    fig.suptitle("Nominal lifecycle scenario for 64-bit ECC at 100 MHz", fontsize=13, fontweight="bold", x=0.06, ha="left")
    retime = {row["candidate_id"] for row in read(results, "candidate_registry") if row.get("control") == "output_retiming"}
    for row in eligible:
        x = float(row["allocated_embodied_kg_co2e"]) * 1e3
        y = float(row["operational_kg_co2e"]) * 1e3
        ax.scatter(x, y, color=BLUE if row["candidate_id"] == "secded_comb" else GREEN, s=48,
                   alpha=0.85, edgecolor="white", linewidth=0.65)
        if row["candidate_id"] == "secded_comb":
            ax.annotate("Extended Hamming", (x, y), xytext=(-8, 4), textcoords="offset points",
                        ha="right", fontsize=8)
        if row["candidate_id"] in retime:
            ax.annotate("Retimed Hsiao", (x, y), xytext=(7, 5), textcoords="offset points", fontsize=8)
    axis(ax, "Allocated manufacturing (g CO₂e)", "Operational (g CO₂e)")
    save(fig, out, "conditional_carbon", preview)


def architecture(results, out, preview):
    plot = {row["candidate_id"]: row for row in read(results, "pareto_frontier")}
    chosen = next((row["candidate_id"] for row in read(results, "joint_vs_sequential") if row["strategy"] == "J1"), None)
    graph = next((row for row in read(results, "graph_features") if row["candidate_id"] == chosen), None)
    if chosen not in plot or "secded_comb" not in plot or graph is None:
        return
    retime = next((row for row in read(results, "baseline_comparison")
                   if row.get("baseline") == "same-code output retiming" and row.get("candidate_energy_pj")), None)
    offset = 1.45 if retime else 0
    fig, ax = plt.subplots(figsize=(10, 3.5 + offset), layout="constrained")
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4 + offset)
    ax.axis("off")
    fig.suptitle("Matched concurrent ECC implementations", fontsize=14, fontweight="bold", x=0.04, ha="left")

    def rectangle(x, y, width, label, color):
        patch = FancyBboxPatch((x, y - 0.28), width, 0.56, boxstyle="round,pad=0.02,rounding_size=0.08",
                               edgecolor=color, facecolor="#f2f7f8", linewidth=1.05)
        ax.add_patch(patch)
        ax.text(x + width / 2, y, label, ha="center", va="center", fontsize=8.5)

    def pipeline(y, label, parity, decoder, row, color):
        ax.text(0.1, y + 0.48, label, fontsize=10.5, fontweight="bold", color=color)
        stations = ((0.1, 1.42, "Capture stage"), (1.92, 2.35, parity),
                    (4.70, 1.94, decoder), (7.05, 1.4, "Output stage"))
        for x, width, text in stations:
            rectangle(x, y, width, text, color)
        for (x, width, _), (next_x, _, _) in zip(stations, stations[1:]):
            ax.annotate("", (next_x - 0.05, y), (x + width + 0.05, y),
                        arrowprops={"arrowstyle": "->", "color": SLATE, "lw": 1.0})
        ax.annotate("", (7.04, y + 0.16), (4.29, y + 0.16),
                    arrowprops={"arrowstyle": "->", "color": SLATE, "lw": 0.9, "connectionstyle": "arc3,rad=-0.31"})
        ax.text(8.7, y, f"{float(row['energy_pj']):.2f} pJ/pair\n{float(row['area_um2']):,.0f} µm²",
                ha="left", va="center", fontsize=9)

    pipeline(2.85 + offset, "Reused Extended Hamming", "Position-based XOR\nparity and syndrome",
             "Position decoder\nand data correction", plot["secded_comb"], BLUE)
    form = {"direct": "Balanced XOR trees", "cse": "Shared XOR terms", "activity": "Activity-ranked XOR DAG"}
    locator = "Factored syndrome\nlocator" if graph["locator"] == "factored" else "Syndrome equality\nlocator"
    pipeline(1.40 + offset, "Phase III joint-search finalist", form[graph["graph"]] + "\nparity and syndrome",
             locator, plot[chosen], GREEN)
    if retime:
        y = 1.40
        ax.text(0.1, y + 0.48, "Phase III retimed Hsiao", fontsize=10.5, fontweight="bold", color=PLUM)
        stations = ((0.1, 1.42, "Capture stage"), (1.92, 2.35, "Balanced parity\nand syndrome"),
                    (4.70, 1.94, "Register syndrome\nand received word"), (7.05, 1.4, "Locate\nand correct"))
        for x, width, name in stations:
            rectangle(x, y, width, name, PLUM)
        for (x, width, _), (next_x, _, _) in zip(stations, stations[1:]):
            ax.annotate("", (next_x - 0.05, y), (x + width + 0.05, y),
                        arrowprops={"arrowstyle": "->", "color": SLATE, "lw": 1})
        ax.text(8.7, y, f"{float(retime['candidate_energy_pj']):.2f} pJ/pair\n"
                f"{float(retime['candidate_area_um2']):,.0f} µm²", ha="left", va="center", fontsize=9)
    ax.text(0.1, 0.32, "Independent encoder and decoder inputs  ·  II = 1  ·  latency = 1  ·  seed 17, 100 MHz",
            color=SLATE, fontsize=8.8)
    save(fig, out, "codec_architectures", preview)


def operation_power(results, out, preview):
    labels = {row["candidate_id"]: row.get("control", "") for row in read(results, "candidate_registry")}
    kept = {"D0_exclusive": "Unisolated", "D1_isolated": "Isolated", "E_shared": "Shared"}
    records = {label: {} for label in kept}
    for row in read(results, "energy_results"):
        label = labels.get(row.get("candidate_id"))
        if label in kept and row["method"] == "B" and row["eligibility"] == "ADMITTED":
            records[label][row["workload"]] = row
    if not all(records[label] for label in kept):
        return
    fig, (left, right) = plt.subplots(1, 2, figsize=(9.1, 3.8), layout="constrained",
                                     gridspec_kw={"width_ratios": [2.5, 1]})
    fig.suptitle("Exclusive codec operation energy and idle power", fontsize=14, fontweight="bold", x=0.055, ha="left")
    cases = ("read_clean", "write_clean", "read_correct_data", "read_correct_check", "read_detect_double")
    offsets = (-0.23, 0, 0.23)
    colors = (SLATE, BLUE, GREEN)
    for (raw, label), offset, color in zip(kept.items(), offsets, colors):
        values = [float(records[raw][name]["energy_pj"]) for name in cases if name in records[raw]]
        positions = [index + offset for index, name in enumerate(cases) if name in records[raw]]
        left.bar(positions, values, width=0.22, color=color, label=label, zorder=3)
        if "idle" in records[raw]:
            right.bar([label], [float(records[raw]["idle"]["idle_w"]) * 1e6], width=0.60, color=color, zorder=3)
    left.set_xticks(range(len(cases)), ["Clean read", "Clean write", "Data-bit\ncorrection", "Check-bit\ncorrection",
                                      "Double-bit\ndetection"])
    left.margins(y=0.18)
    left.legend(loc="upper center", ncol=3, frameon=False, fontsize=8)
    axis(left, "", "Method B energy (pJ/operation)")
    axis(right, "Clocked idle", "Method B power (µW)")
    save(fig, out, "operation_and_idle", preview)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--results", type=Path, default=CAMPAIGN / "results")
    cli.add_argument("--output", type=Path, default=CAMPAIGN / "figures")
    cli.add_argument("--preview", type=Path)
    args = cli.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for render in (architecture, physical_screening, strategy, robustness, ablation, lifecycle, operation_power):
        render(args.results, args.output, args.preview)
    write_json(args.output / "manifest.json", {
        "source_results_manifest_sha256": digest(args.results / "manifest.json"),
        "figures_sha256": {path.name: digest(path) for path in sorted(args.output.glob("*.svg"))},
    })


if __name__ == "__main__":
    main()
