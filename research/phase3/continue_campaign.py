"""Run the recorded follow-up stages and measure new routes as they finish."""

import argparse
from contextlib import ExitStack, contextmanager
from pathlib import Path
import time

from campaign import architecture_controls, candidate_job, investigate, output_retiming, prepare
from common import CONTRACT, DEFAULT_RAW, PHYSICAL, digest, read_json, remaining, state, storage, worker_lock, write_json
from extended_physical import diagnose, hold_out, legacy_hsiao
from matrix import hamming, minimum
from physical import results_directory
from power import characterize
from retiming_study import compare
from sram_integration import integrate
from supplemental_search import promote
from workload import MIX_CASES, OP_CLASSES


@contextmanager
def wait_worker(root, name):
    with ExitStack() as stack:
        while True:
            try:
                stack.enter_context(worker_lock(root, name))
                break
            except OSError:
                if remaining(root) < 120:
                    raise
                time.sleep(10)
        yield


def wait_for(root, criterion, cycles=120):
    for _ in range(cycles):
        if criterion():
            return
        if remaining(root) < 120:
            break
        time.sleep(5)
    raise RuntimeError("Timed out waiting for a prerequisite receipt")


def ensure_initial(root):
    choices = read_json(root / "design/frozen-route-plan.json")["route_choices"]
    jobs = [f"route-{name}-seed17-10ns" for name in sorted(set(choices.values()) - {None})]

    def complete():
        for job in jobs:
            path = root / "eda" / job / "record.json"
            if not path.is_file():
                return False
            if read_json(path)["eligibility"] == "ADMITTED" and not (
                root / "activity" / job / "uniform/record.json"
            ).is_file():
                return False
        return True

    wait_for(root, complete, cycles=240)


def common_floorplan_treatment(root):
    space = prepare(root)
    plan = read_json(root / "design/frozen-route-plan.json")["route_choices"]
    for ident in sorted({plan[name] for name in CONTRACT["search"]["strategies"]} - {None}):
        candidate_job(root, space.candidates[ident], "route", group="equal-budget-floorplan",
                      switches=("CORE_UTILIZATION=40",))


def run_physical(root):
    progress = root / "continuation"
    progress.mkdir(exist_ok=True)
    steps = (
        ("retiming", lambda: compare(root, "route")),
        ("retiming-held-out", lambda: compare(root, "held-out-route")),
        ("equal-budget-held-out", lambda: hold_out(root)),
        ("exclusive-controls", lambda: investigate(root, routes=True,
          subset=("D0_exclusive", "D1_isolated", "E_shared"))),
        ("existing-hsiao", lambda: legacy_hsiao(root)),
        ("pipeline-and-width", lambda: investigate(root, routes=True,
          subset=("F_syndrome_cuts", "F_input_cuts", "width32"))),
        ("macro-integration", lambda: integrate(root, route=True)),
        ("supplemental-promotion", lambda: promote(root, route=True)),
        ("single-factor-diagnostics", lambda: diagnose(root, None)),
        ("equal-budget-floorplan", lambda: common_floorplan_treatment(root)),
    )
    state_file = progress / "physical.json"
    receipt = (read_json(state_file) if state_file.is_file()
               else {"stages": {}, "complete": False, "phase3_deadline_utc": state(root)["deadline_utc"]})
    seed_jobs = root / "design/frozen-route-plan.json"
    wait_for(root, seed_jobs.is_file)
    ensure_initial(root)
    for label, task in steps:
        if label in receipt["stages"]:
            continue
        start = time.monotonic()
        status, reason = "COMPLETED", None
        try:
            with wait_worker(root, "physical"):
                if remaining(root) < 120:
                    raise RuntimeError("Original campaign deadline reached")
                print(f"Follow-up {label} started", flush=True)
                task()
        except (ValueError, RuntimeError, OSError) as exc:
            status, reason = "BLOCKED_OR_FAILED", str(exc)
        receipt["stages"][label] = {"status": status, "reason": reason, "elapsed_seconds": time.monotonic() - start,
                                    "sampled_storage": storage(root)}
        print(f"Follow-up {label}: {status}{' — ' + reason if reason else ''}", flush=True)
        write_json(state_file, receipt)
    receipt["complete"] = True
    write_json(state_file, receipt)


def measurement_scope(raw, candidates):
    spec = raw["spec"]
    group, top = spec["group"], spec["top"]
    if group in ("optimization", "SRAM22_256x72"):
        return None
    if group == "historical-hsiao-controls":
        return minimum(64), 1, False, ("uniform", "correlated", "low_hd", "idle")
    if group == "G01-OFAT":
        return hamming(64), 3 if "pipelined" in top or "pipe_" in top else 1, False, ("uniform",)
    cand = candidates[spec["qualification"]["candidate_id"]]
    cases = ("uniform", "correlated", "low_hd", "idle")
    if cand.exclusive:
        cases += OP_CLASSES[:-1] + MIX_CASES + tuple(CONTRACT["workloads"]["held_out"])
    elif group in ("retiming-held-out", "held-out"):
        cases = ("uniform", "idle", *CONTRACT["workloads"]["held_out"])
    return cand.code, cand.latency, cand.exclusive, cases


def measure(root):
    candidates = prepare(root).candidates
    candidates.update({cand.identity: cand for cand in (*architecture_controls().values(), output_retiming())})
    state_file = root / "continuation/physical.json"
    observed = set()
    while remaining(root) > 180:
        for path in sorted((root / "eda").glob("*/record.json")):
            if path in observed:
                continue
            row = read_json(path)
            observed.add(path)
            if row["eligibility"] != "ADMITTED" or row["spec"]["group"] == "G01":
                continue
            scope = measurement_scope(row, candidates)
            if scope is None:
                continue
            spec = row["spec"]
            routed = results_directory(path.parent, spec["top"], spec["seed"])
            for file in PHYSICAL["required_route_artifacts"]:
                rel = (routed / file).relative_to(path.parent).as_posix()
                if digest(routed / file) != row["artifact_sha256"][rel]:
                    raise ValueError("Changed physical route before Method B")
            code, latency, exclusive, cases = scope
            with wait_worker(root, "activity"):
                for case in cases:
                    characterize(root, code, spec["job"], routed, spec["top"], latency,
                                 spec["clock_period_ns"], case, exclusive=exclusive)
        validation_path = root / "design/held-out-plan.json"
        if validation_path.is_file():
            pair = read_json(validation_path)
            for ident in (pair["selected"], pair["comparator"]):
                job = f"route-{ident}-seed17-10ns"
                if job not in observed:
                    netlist = results_directory(root / "eda" / job, "p3_codec", 17)
                    with wait_worker(root, "activity"):
                        for case in CONTRACT["workloads"]["held_out"]:
                            characterize(root, candidates[ident].code, job, netlist, "p3_codec", 1, 10, case)
                    observed.add(job)
        if state_file.is_file() and read_json(state_file)["complete"]:
            new_paths = set((root / "eda").glob("*/record.json")) - observed
            if not new_paths:
                return
        time.sleep(10)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    cli.add_argument("action", choices=("physical", "activity"))
    args = cli.parse_args()
    root = args.raw.resolve()
    state(root)
    with worker_lock(root, f"continuation-{args.action}"):
        if args.action == "physical":
            run_physical(root)
        else:
            measure(root)


if __name__ == "__main__":
    main()
