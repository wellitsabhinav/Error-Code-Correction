"""Checkpoint Phase III candidate selection and run bounded, pinned experiments."""

import argparse
import hashlib
import json
from pathlib import Path
import time
from contextlib import ExitStack

from common import CONTRACT, DEFAULT_RAW, PACKAGE, PHYSICAL, REPO, digest, read_json, state, worker_lock, write_json
from formal import qualify
from matrix import balanced, hamming
from physical import parent_source, run_job
from rtl import construct, emit
from screen import SEARCH, analyze, choose_route, enumerate_space, initial_choices, refine_joint
from workload import development_batches

TOP = "p3_codec"


def checkpoint(path, value):
    if path.is_file():
        if read_json(path) != json.loads(json.dumps(value)):
            raise ValueError(f"Checkpoint differs from the declared experiment: {path.name}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, value)


def prepare(root):
    space = enumerate_space()
    candidates = {}
    for ident, candidate in space.candidates.items():
        rtl, _ = emit(candidate)
        candidates[ident] = {"candidate_id": ident, "code_id": candidate.code.code_id,
                             "matrix_sha256": candidate.code.matrix_id,
                             "rtl_sha256": hashlib.sha256(rtl.encode("ascii")).hexdigest(),
                             "architecture": candidate.architecture, "latency_cycles": candidate.latency,
                             "basis": candidate.basis, "locator": candidate.locator, "graph": candidate.graph,
                             "codeword_compatibility": "Same ordered code ID required; otherwise re-encode."}
    checkpoint(root / "design" / "space.json", {
        "candidates": candidates, "matrix_properties": space.codes, "graph_features": space.features,
        "anchors": space.anchors, "evidence_class": "GF2_GRAPH_PROXY",
    })
    print(f"{len(space.codes)} validated matrices and {len(candidates)} graph candidates", flush=True)
    return space


def source_files(root, candidate, proof):
    directory = root / "source" / candidate.identity
    source, _, _ = parent_source(root)
    constraints = (source / PHYSICAL["source_constraints"]).read_bytes()
    rtl, _ = emit(candidate)
    manifest = {
        "codec.sv": rtl.encode("ascii"), "ecc.sdc": constraints,
        "config.mk": (
            f"export DESIGN_NAME = {TOP}\n"
            "export PLATFORM = sky130hd\n"
            "export VERILOG_FILES = /rev2-repo/codec.sv\n"
            "export SDC_FILE = /rev2-repo/ecc.sdc\n"
            "export ADDER_MAP_FILE :=\n"
            "export CORE_UTILIZATION = 35\n"
            "export CORE_ASPECT_RATIO = 1\n"
            "export CORE_MARGIN = 10\n"
            "export PLACE_DENSITY = 0.55\n"
        ).encode("ascii"),
    }
    if hashlib.sha256(manifest["codec.sv"]).hexdigest() != proof["rtl_sha256"]:
        raise ValueError("Candidate RTL differs from its formal proof")
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in manifest.items():
        file = directory / name
        if file.exists():
            if file.read_bytes() != content:
                raise ValueError(f"Conflicting staged candidate source: {file}")
        else:
            file.write_bytes(content)
    return directory


def candidate_job(root, candidate, mode, *, seed=None, period=None, group="optimization", switches=()):
    seed = PHYSICAL["development_seed"] if seed is None else seed
    period = PHYSICAL["clock_period_ns"] if period is None else period
    tag = ("-" + hashlib.sha256(repr(switches).encode()).hexdigest()[:8]) if switches else ""
    job = f"{mode}-{candidate.identity}-seed{seed}-{period:g}ns{tag}"
    prior = root / "eda" / job / "record.json"
    if prior.is_file():
        receipt = read_json(prior)["spec"]["qualification"]
        proof_path = root / receipt["formal_artifact_reference"]
        if digest(proof_path) != receipt["formal_receipt_sha256"]:
            raise ValueError("Physical receipt refers to a changed qualification")
        proof = read_json(proof_path)
        from formal import verify_receipt
        verify_receipt(proof_path.parent, proof)
    else:
        proof = qualify(candidate, root)
    if proof["status"] != "PASS":
        return {"eligibility": "REJECTED_FORMAL", "candidate_id": candidate.identity,
                "formal_artifact_reference": proof["artifact_reference"]}
    source = source_files(root, candidate, proof)
    return run_job(root, job,
                   config="/rev2-repo/config.mk", source=source, seed=seed, period=period, top=TOP,
                   mode=mode, group=group, switches=switches, qualification={
                       "status": proof["status"], "rtl_sha256": proof["rtl_sha256"],
                       "formal_receipt_sha256": digest(root / proof["artifact_reference"]),
                       "formal_artifact_reference": proof["artifact_reference"],
                       "candidate_id": candidate.identity, "code_id": candidate.code.code_id,
                       "latency_cycles": candidate.latency, "exclusive": candidate.exclusive,
                   })


def optimize(root, space, synth_only=False):
    orders = initial_choices(space)
    checkpoint(root / "design" / "initial-orders.json", orders)
    mapped, history = {}, []

    def evaluate(strategy, ident):
        cache_hit = ident in mapped
        if not cache_hit:
            mapped[ident] = candidate_job(root, space.candidates[ident], "synth")
        result = mapped[ident]
        history.append({
            "strategy": strategy, "phase": "mapped", "candidate_id": ident,
            "reused_between_strategies": cache_hit, "eligibility": result["eligibility"],
            "artifact_reference": ("eda/" + result["spec"]["job"] + "/record.json"
                                   if "spec" in result else result["formal_artifact_reference"]),
            "evidence_class": "MAPPED_TOOL_SCREEN",
        })
        write_json(root / "design" / "optimization-progress.json", history)

    for name, ident in space.anchors.items():
        if name != "B0_generated":
            evaluate(name, ident)
    for strategy, order in orders.items():
        for ident in order[:]:
            evaluate(strategy, ident)
        while strategy == "J1" and len(order) < SEARCH["per_strategy_synthesis"]:
            order.append(refine_joint(space, order, mapped))
            evaluate(strategy, order[-1])
    if len(mapped) > SEARCH["synthesis_limit"]:
        raise RuntimeError("Unique synthesis evaluation cap exceeded")
    chosen = {strategy: choose_route(strategy, space, order, mapped) for strategy, order in orders.items()}
    controls = {name: ident for name, ident in space.anchors.items()
                if name != "B0_generated" and mapped[ident]["eligibility"] == "SCREENING_ONLY"}
    plans = chosen | controls
    if len(set(plans.values()) - {None}) > SEARCH["route_limit"]:
        raise RuntimeError("Initial route evaluation cap exceeded")
    checkpoint(root / "design" / "frozen-route-plan.json", {
        "synthesis_orders": orders, "route_choices": plans, "mapped_unique": len(mapped),
        "per_strategy_synthesis_limit": SEARCH["per_strategy_synthesis"], "per_strategy_route_limit": 1,
        "considered_candidates": len(space.features), "held_out_inputs_used": False,
    })
    print("Frozen route choices: " + json.dumps(plans), flush=True)
    if not synth_only:
        seen = set()
        for strategy, ident in plans.items():
            if ident is None or ident in seen:
                continue
            candidate_job(root, space.candidates[ident], "route")
            seen.add(ident)


def architecture_controls():
    code = balanced(64)
    batches = development_batches()
    return {
        "D0_exclusive": construct(code, "cse", "factored", batches, architecture="exclusive"),
        "D1_isolated": construct(code, "cse", "factored", batches, architecture="isolated"),
        "E_shared": construct(code, "cse", "factored", batches, architecture="shared"),
        "F_input_cuts": construct(code, "cse", "factored", batches, architecture="input_cuts"),
        "F_syndrome_cuts": construct(code, "cse", "factored", batches, architecture="syndrome_cuts"),
        "row_basis_ablation": construct(code, "cse", "factored", batches, basis="parity_preserving"),
        "width32": construct(balanced(32), "cse", "factored", development_batches(width=32)),
    }


def output_retiming():
    batches = development_batches()
    return construct(balanced(64), "direct", "compare", batches, architecture="output_retimed")


def investigate(root, routes=False, subset=None):
    controls = architecture_controls()
    values = {}
    for name, candidate in controls.items():
        rtl, registers = emit(candidate)
        values[name] = analyze(candidate, development_batches(width=candidate.code.k), registers) | {
            "rtl_sha256": hashlib.sha256(rtl.encode("ascii")).hexdigest(),
            "formal": qualify(candidate, root),
        }
    checkpoint(root / "design" / "architecture-controls.json", values)
    if routes:
        for name in subset or ("D0_exclusive", "D1_isolated", "E_shared", "F_syndrome_cuts", "F_input_cuts"):
            candidate_job(root, controls[name], "route", group="architecture-control")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--wait-for-physical", action="store_true")
    parser.add_argument("--control", action="append", choices=(
        "D0_exclusive", "D1_isolated", "E_shared", "F_syndrome_cuts", "F_input_cuts", "width32"))
    parser.add_argument("--candidate")
    parser.add_argument("--output", type=Path)
    parser.add_argument("action", choices=("prepare", "design", "synth", "qualify-controls", "route-controls", "emit"))
    opts = parser.parse_args()
    if opts.action == "emit":
        if not opts.candidate or not opts.output:
            parser.error("emit requires --candidate and --output")
        designs = enumerate_space().candidates
        designs.update({candidate.identity: candidate for candidate in architecture_controls().values()})
        candidate = output_retiming()
        designs[candidate.identity] = candidate
        if opts.candidate not in designs:
            parser.error("candidate ID is outside the declared design space")
        opts.output.write_bytes(emit(designs[opts.candidate])[0].encode("ascii"))
        return
    root = opts.raw.resolve()
    state(root)
    if opts.action == "qualify-controls":
        with worker_lock(root, "qualification"):
            investigate(root)
        return
    if opts.action in ("prepare", "design", "synth"):
        with worker_lock(root, "design"):
            space = prepare(root)
        if opts.action == "prepare":
            return
    with ExitStack() as locks:
        while True:
            try:
                locks.enter_context(worker_lock(root))
                break
            except OSError:
                if not opts.wait_for_physical:
                    raise
                time.sleep(10)
        if opts.action == "route-controls":
            investigate(root, routes=True, subset=opts.control)
        else:
            optimize(root, space, synth_only=opts.action == "synth")


if __name__ == "__main__":
    main()
