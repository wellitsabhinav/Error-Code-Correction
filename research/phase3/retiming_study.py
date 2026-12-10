"""Run the predeclared same-code output register retiming comparison."""

import argparse
import hashlib
from pathlib import Path
import time

from campaign import candidate_job, checkpoint, output_retiming, prepare
from common import CONTRACT, DEFAULT_RAW, PHYSICAL, digest, read_json, state, worker_lock
from formal import qualify
from physical import results_directory
from power import characterize
from rtl import emit
from screen import analyze
from workload import development_batches


def compare(root, action):
    space = prepare(root)
    anchor = space.candidates[space.anchors["B3"]]
    candidate = output_retiming()
    rtl, registers = emit(candidate)
    proof = qualify(candidate, root)
    if proof["status"] != "PASS":
        raise RuntimeError(f"Retimed architecture failed its RTL proof: {proof['error']}")
    boundaries = {
        "reference": anchor.identity, "alternative": candidate.identity, "code_id": anchor.code.code_id,
        "difference": "Register raw echo and syndrome, then locate and correct from those registered operands.",
        "held_out_seeds": PHYSICAL["held_out_seeds"], "held_out_workloads": CONTRACT["workloads"]["held_out"],
        "promotion_threshold": CONTRACT["search"]["materiality_percent"], "seed17_selection_fixed": True,
    }
    checkpoint(root / "design/retiming-plan.json", boundaries)
    row = analyze(candidate, development_batches(), registers)
    checkpoint(root / "design/retiming-control.json", row | {
        "rtl_sha256": hashlib.sha256(rtl.encode("ascii")).hexdigest(), "formal": proof,
    })
    print("Retiming alternative " + candidate.identity + " against " + anchor.identity, flush=True)
    if action == "qualify":
        return
    if action == "route":
        candidate_job(root, candidate, "route", group="output-retiming")
        return
    if action == "held-out-route":
        baseline_db = root / "eda" / f"route-{anchor.identity}-seed17-10ns/record.json"
        candidate_db = root / "eda" / f"route-{candidate.identity}-seed17-10ns/record.json"
        baseline = read_json(baseline_db)
        retimed = read_json(candidate_db)
        if baseline["eligibility"] != retimed["eligibility"] or retimed["eligibility"] != "ADMITTED":
            raise RuntimeError("The seed-17 retiming comparison has no matched admitted routes")
        minimum_area = boundaries["promotion_threshold"]["area"]
        if (1 - retimed["area_um2"] / baseline["area_um2"]) * 100 < minimum_area:
            raise RuntimeError("The seed-17 retiming comparison did not meet the area promotion threshold")
        for seed in PHYSICAL["held_out_seeds"]:
            for item in (anchor, candidate):
                path = root / "eda" / f"route-{item.identity}-seed{seed}-10ns/record.json"
                if path.is_file() and item.identity == anchor.identity:
                    row = read_json(path)
                    if row["spec"]["qualification"]["rtl_sha256"] != hashlib.sha256(emit(item)[0].encode()).hexdigest():
                        raise ValueError("Retiming control identity contradicts the held-out archive")
                    continue
                candidate_job(root, item, "route", seed=seed, group="retiming-held-out")
        return
    for seed in (17, *PHYSICAL["held_out_seeds"]):
        for item in (anchor, candidate):
            job = f"route-{item.identity}-seed{seed}-10ns"
            path = root / "eda" / job / "record.json"
            if not path.is_file() or read_json(path)["eligibility"] != "ADMITTED":
                continue
            route = read_json(path)
            netlist = results_directory(path.parent, "p3_codec", seed)
            for name in PHYSICAL["required_route_artifacts"]:
                relative = (netlist / name).relative_to(path.parent).as_posix()
                if digest(netlist / name) != route["artifact_sha256"][relative]:
                    raise ValueError("Changed retiming physical artifact")
            cases = ("uniform", "idle", "correlated", "low_hd") if seed == 17 else (
                "uniform", *CONTRACT["workloads"]["held_out"])
            for workload in cases:
                characterize(root, item.code, job, netlist, "p3_codec", 1, 10.0, workload)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    cli.add_argument("--wait", action="store_true")
    cli.add_argument("action", choices=("qualify", "route", "power", "held-out-route"))
    args = cli.parse_args()
    root = args.raw.resolve()
    state(root)
    kind = "activity" if args.action == "power" else "retiming-qualification" if args.action == "qualify" else "physical"
    lock = worker_lock(root, kind)
    end = time.monotonic() + 2700
    while True:
        try:
            lock.__enter__()
            break
        except OSError:
            if not args.wait or time.monotonic() >= end:
                raise
            time.sleep(10)
            lock = worker_lock(root, kind)
    try:
        compare(root, args.action)
    finally:
        lock.__exit__(None, None, None)


if __name__ == "__main__":
    main()
