"""Run controlled physical diagnostics, legacy Hsiao and frozen hold-out pairs."""

import argparse
import json
from pathlib import Path
import re

from campaign import candidate_job, checkpoint, prepare
from common import CONTRACT, DEFAULT_RAW, PHYSICAL, digest, read_json, state, worker_lock
from formal import verify_receipt
from matrix import minimum
from physical import PARENT_TOPS, parent_source, results_directory, run_job
from power import characterize
from sram_integration import blob, exact_write, frozen_input

BREADTH = "campaigns/date_2027_breadth_remediation"
DIAGNOSTICS = {
    "synth_nofsm": ("synth", ("SYNTH_ARGS=-nofsm",)),
    "abc_area": ("synth", ("ABC_AREA=1",)),
    "auto_util40": ("route", ("CORE_UTILIZATION=40",)),
    "fixed_common_outline": ("route", ("CORE_UTILIZATION=", "DIE_AREA=0 0 260 260", "CORE_AREA=10 10 250 250")),
    "cts_cluster16": ("route", ("CTS_CLUSTER_SIZE=16",)),
    "gpl_only_seed13": ("route", ("GPL_RANDOM_SEED=13",)),
}


def diagnose(root, subset):
    sources, _, _ = parent_source(root)
    checkpoint(root / "design" / "physical-diagnostic-plan.json", DIAGNOSTICS)
    for profile, (mode, switches) in DIAGNOSTICS.items():
        if subset and profile not in subset:
            continue
        for arch, top in PARENT_TOPS.items():
            run_job(root, f"diagnostic-{profile}-{arch}", config=f"/rev2-repo/scripts/revision2/configs/{arch}.mk",
                    source=sources, top=top, seed=17, period=10.0, mode=mode, group="G01-OFAT",
                    switches=switches)


def legacy_hsiao(root, *, power_only=False):
    contract_path = f"{BREADTH}/physical/contract_v1.json"
    settings = json.loads(blob(contract_path))
    proofs = json.loads(blob(f"{BREADTH}/formal/results/A_formal_qualification.json"))
    if proofs["formal_status"] != "PASS":
        raise ValueError("Registered Hsiao equivalence was never admitted")
    for key in ("A_hsiao_flat", "A_hsiao_hierarchical"):
        spec = settings["architectures"][key]
        top = spec["design_top"]
        job = "legacy-" + key.lower()
        if power_only:
            receipt = root / "eda" / job / "record.json"
            if receipt.is_file() and read_json(receipt)["eligibility"] == "ADMITTED":
                routed = results_directory(receipt.parent, top, 17)
                for name in PHYSICAL["required_route_artifacts"]:
                    key_path = (routed / name).relative_to(receipt.parent).as_posix()
                    if digest(routed / name) != read_json(receipt)["artifact_sha256"][key_path]:
                        raise ValueError(f"Conflicting legacy Hsiao reroute: {name}")
                for scenario in ("uniform", "correlated", "low_hd", "idle"):
                    characterize(root, minimum(64), job, routed, top, 1, 10.0, scenario)
            continue
        work = root / "source" / job
        config = blob(spec["config"])
        source_files = spec["sources"] + re.findall(r"/breadth-repo/(\S+\.sdc)", config.decode("ascii"))
        staging = {}
        for path in source_files:
            data = blob(path)
            if path in settings["source_hashes"]:
                data, staging[path] = frozen_input(data, settings["source_hashes"][path], path)
            exact_write(work / path, data)
        exact_write(work / "source-materialization.json", (json.dumps(staging, indent=2) + "\n").encode())
        exact_write(work / "config.mk", config.replace(b"/breadth-repo/", b"/rev2-repo/"))
        run_job(root, job, config="/rev2-repo/config.mk", source=work, top=top, seed=17, period=10.0,
                mode="route", group="historical-hsiao-controls",
                qualification={"status": "PASS", "historical_equivalence_proof": proofs["proofs"],
                               "code_id": minimum(64).code_id,
                               "implementation_id": spec["implementation_id"]})


def freeze_selection(root):
    path = root / "design/held-out-plan.json"
    if path.is_file():
        plan = read_json(path)
        if any(digest(root / row["receipt"]) != row["sha256"] for row in plan["observations"].values()):
            raise ValueError("A development receipt changed after held-out selection")
        return plan
    route_plan = read_json(root / "design/frozen-route-plan.json")["route_choices"]
    development = {}
    for candidate in sorted(set(route_plan.values()) - {None}):
        job = f"route-{candidate}-seed17-10ns"
        route = read_json(root / "eda" / job / "record.json")
        if route["eligibility"] != "ADMITTED":
            continue
        receipt = root / "activity" / job / "uniform/record.json"
        row = read_json(receipt)
        if row["status"] == "ADMITTED":
            development[candidate] = {
                "energy_pj": row["results"]["B"]["energy_pj"], "area_um2": route["area_um2"],
                "receipt": receipt.relative_to(root).as_posix(), "sha256": digest(receipt),
            }
    rank = sorted(development, key=lambda i: (development[i]["energy_pj"], development[i]["area_um2"], i))
    if len(rank) < 2:
        raise RuntimeError("Two admitted development candidates are required for a matched hold-out pair")
    controls = set(route_plan[key] for key in ("B1_B2", "B3", "B4", "B5") if key in route_plan)
    candidate = next((i for i in rank if i not in controls), rank[0])
    benchmark = next((i for i in rank if i in controls and i != candidate), next(i for i in rank if i != candidate))
    plan = {
        "selected": candidate, "comparator": benchmark, "joint_selection": route_plan["J1"],
        "criterion": "Minimum seed-17 uniform Method B energy among optimized non-control finalists. "
                     "Comparator is the strongest remaining admitted prior-art control. "
                     "Area and candidate ID break energy ties.",
        "observations": development, "seeds": PHYSICAL["held_out_seeds"],
        "workloads": CONTRACT["workloads"]["held_out"],
        "sealed_before_held_out_power": True,
    }
    checkpoint(path, plan)
    return plan


def hold_out(root, *, power=False):
    space = prepare(root)
    plan = freeze_selection(root)
    print("Frozen validation pair: " + json.dumps({key: plan[key] for key in ("selected", "comparator")}), flush=True)
    for seed in plan["seeds"]:
        for ident in (plan["selected"], plan["comparator"]):
            candidate = space.candidates[ident]
            if not power:
                archived = root / "eda" / f"route-{ident}-seed{seed}-10ns/record.json"
                if archived.is_file():
                    evidence = read_json(archived)
                    qualification = evidence["spec"]["qualification"]
                    if (qualification["candidate_id"] != ident or evidence["spec"]["switches"]
                            or evidence["spec"]["seed"] != seed or evidence["spec"]["clock_period_ns"] != 10.0):
                        raise ValueError("The archived hold-out run conflicts with the declared identity")
                    verify_receipt(archived.parent, evidence)
                    continue
                candidate_job(root, candidate, "route", seed=seed, group="held-out")
                continue
            job = f"route-{ident}-seed{seed}-10ns"
            route = root / "eda" / job / "record.json"
            if not route.is_file() or read_json(route)["eligibility"] != "ADMITTED":
                continue
            physical = read_json(route)
            netdir = results_directory(route.parent, physical["spec"]["top"], seed)
            for file in PHYSICAL["required_route_artifacts"]:
                local = (netdir / file).relative_to(route.parent).as_posix()
                if digest(netdir / file) != physical["artifact_sha256"][local]:
                    raise ValueError("Held-out route artifact has changed")
            for scenario in ("uniform", *plan["workloads"]):
                characterize(root, candidate.code, job, netdir, physical["spec"]["top"], candidate.latency,
                             10.0, scenario)
    if power:
        for ident in (plan["selected"], plan["comparator"]):
            candidate = space.candidates[ident]
            job = f"route-{ident}-seed17-10ns"
            directory = root / "eda" / job
            for scenario in plan["workloads"]:
                characterize(root, candidate.code, job, results_directory(directory, "p3_codec", 17),
                             "p3_codec", candidate.latency, 10.0, scenario)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    cli.add_argument("action", choices=("diagnose", "hsiao", "hsiao-power", "holdout", "holdout-power"))
    cli.add_argument("--profile", choices=tuple(DIAGNOSTICS), action="append")
    args = cli.parse_args()
    root = args.raw.resolve()
    state(root)
    with worker_lock(root, "activity" if args.action.endswith("-power") else "physical"):
        if args.action == "diagnose":
            diagnose(root, args.profile)
        elif args.action.startswith("hsiao"):
            legacy_hsiao(root, power_only=args.action.endswith("-power"))
        else:
            hold_out(root, power=args.action.endswith("-power"))


if __name__ == "__main__":
    main()
