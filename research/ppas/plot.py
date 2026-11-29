"""Render the seed-13, fixed-die SRAM22 decision example from the PPAS tables."""

import argparse
import csv
import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402
from matplotlib.ticker import PercentFormatter  # noqa: E402


ROOT = Path(__file__).resolve().parent
COHORT = "iscas_sram22/seed13/READ_CLEAN"
COLORS = {"ink": "#233142", "blue": "#1557a3", "orange": "#a34221", "grid": "#d5dfe9"}


def records(name):
    with (ROOT / name).open(encoding="utf-8", newline="") as stream:
        return [row for row in csv.DictReader(stream) if row["cohort"] == COHORT and row["model"] == "fixed"]


def figure():
    crossing = next(row for row in records("CARBON_BUDGET_BOUNDARIES.csv")
                    if row["crossover_status"] == "INTERIOR_REVERSAL")
    if "/hsiao_" not in crossing["pair_left"] or "/secded_" not in crossing["pair_right"]:
        raise ValueError("Unexpected sign convention for the selected SRAM22 crossover")
    rows = {row["architecture"]: row for row in records("ROBUST_FEASIBILITY.csv")
            if row["budget_anchor"] == "FIRST_NOMINAL_ENTRY"}
    u = float(crossing["utilization_equal_cost"])
    idle, active = (float(crossing[f"left_minus_right_at_{state}_kg"]) * 1e6 for state in ("idle", "full_active"))

    with plt.rc_context({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "text.color": COLORS["ink"], "axes.labelcolor": COLORS["ink"], "svg.hashsalt": "greens-ppas"}):
        fig, (duty, budget) = plt.subplots(1, 2, figsize=(11.5, 4.2))
        fig.subplots_adjust(top=0.72, bottom=0.19, left=0.105, right=0.96, wspace=0.48)
        fig.text(0.105, 0.93, "Carbon feasibility for SRAM22 clean reads", fontsize=17, weight="bold")
        fig.text(0.105, 0.855, "ISCAS seed 13  ·  Five years  ·  Fixed-die manufacturing  ·  ECC-logic operation only", fontsize=10)
        duty.set_title("Lifecycle preference changes with utilization", fontsize=11, loc="left", pad=10)
        duty.axhline(0, color=COLORS["grid"], lw=1.2)
        duty.plot([0, 0.25], [idle, idle + 0.25 * (active - idle)], color=COLORS["blue"], lw=2.5)
        duty.scatter([u], [0], c=COLORS["blue"], zorder=3)
        duty.annotate(f"Tie at {u:.2%}", (u, 0), xytext=(11, 14), textcoords="offset points")
        duty.set(xlim=(0, 0.25), xlabel="Active batch utilization", ylabel="Hsiao − SECDED (mg CO₂e)")
        duty.xaxis.set_major_formatter(PercentFormatter(1.0))
        duty.text(0.010, -52, "Hsiao lower", fontsize=9)
        duty.text(0.245, 16, "SECDED lower", ha="right", fontsize=9)

        budget.set_title("Budgets at 25% utilization", fontsize=11, loc="left", pad=10)
        for y, architecture in enumerate(("SECDED", "HSIAO_SECDED")):
            row = rows[architecture]
            lower, upper = (float(row[key]) * 1000 for key in ("nominal_required_budget_kg", "robust_required_budget_kg"))
            budget.hlines(y, lower, upper, lw=2, color=COLORS["grid"])
            for value, color in ((lower, COLORS["blue"]), (upper, COLORS["orange"])):
                budget.scatter(value, y, color=color, zorder=3)
                budget.annotate(f"{value:.3f}", (value, y), xytext=(0, 10), textcoords="offset points",
                                ha="center", color=color, fontsize=9)
        budget.set(yticks=[0, 1], yticklabels=["SECDED", "Hsiao"], ylim=(-0.55, 1.6),
                   xlim=(177, 197), xlabel="Minimum budget (g CO₂e)")
        budget.spines["left"].set_visible(False)
        budget.tick_params(axis="y", length=0)
        budget.text(0.09, 0.04, "Nominal", color=COLORS["blue"], transform=budget.transAxes, fontsize=9)
        budget.text(0.79, 0.04, "Worst case", color=COLORS["orange"], transform=budget.transAxes, fontsize=9)
        return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the data and SVG using Matplotlib 3.9.2")
    args = parser.parse_args()
    stream = io.BytesIO()
    with plt.rc_context({"svg.hashsalt": "greens-ppas"}):
        figure().savefig(stream, format="svg", metadata={"Date": None, "Title": "SRAM22 clean-read carbon feasibility"})
    # Matplotlib emits trailing spaces in multiline path attributes.
    svg = b"\n".join(line.rstrip(b" \t") for line in stream.getvalue().splitlines()) + b"\n"
    path = ROOT / "sram22_feasibility.svg"
    if args.check:
        if path.read_bytes() != svg:
            raise ValueError("PPAS figure differs from the derived data")
    else:
        path.write_bytes(svg)


if __name__ == "__main__":
    main()
