"""Freeze development constants, then score independent Phase III workloads."""

import argparse
from collections import Counter
from dataclasses import dataclass
from itertools import chain
import math

from preflight import CONTRACT, HERE, RAW, SCREEN_RAW, check_campaign, digest, read_json, verified
from common import worker_lock, write_json
from evidence import Archive, IDLE, MANIFEST, SIDES, WRITE, active, boundaries, parity, rtl_network, verify_rtl
from mapped import HALF_V_SQUARED, Routed, switching
from optimize import BoundaryCost, candidate_selection, optimizer_check, transition_totals
from replay import instance_power


@dataclass(frozen=True)
class PhysicalScreen:
    archive: Archive
    controls: dict
    networks: dict
    routes: dict
    linear: dict
    standby: tuple
    qualification: dict


def context():
    archive = Archive()
    controls = {name: archive.control(name) for name in CONTRACT["physical"]["controls"]}
    networks = {side: rtl_network(archive, side, controls["D1"]["rtl"]) for side in SIDES}
    for side, expected in networks.items():
        if rtl_network(archive, side, controls["D0"]["rtl"]) != expected:
            raise ValueError("D0/D1 linear RTL graphs must match")
    attempts = sorted(RAW.glob("s00-*/qualification.json"))
    if len(attempts) != 1:
        raise ValueError("A uniquely identified S00 qualification receipt is required")
    qualification = read_json(attempts[0])
    for file, sha in qualification["artifacts"].items():
        verified(attempts[0].parent / file, sha)
    if not qualification["static_opensta_agreement"]:
        raise ValueError("OpenSTA state-conditioned leakage is unavailable")
    lib = read_json(attempts[0].parent / "cells.json")
    routes = {name: Routed(controls[name]["files"], lib) for name in ("D0", "D1")}
    linear = {label: {s: route.affine_parity(s, networks[s].output_masks) for s in SIDES}
              for label, route in routes.items()}
    return PhysicalScreen(archive, controls, networks, routes, linear,
                          routes["D1"].standby("decoder"), qualification)


def weights(context, side):
    return tuple((form, context.routes["D1"].cap_pf[node])
                 for node, (form, _) in context.linear["D1"][side].items())


def replay_directory(stage):
    receipts = sorted(RAW.glob(f"replay-{stage}-*/replay.json"))
    if len(receipts) != 1:
        raise ValueError(f"An exact D1 replay receipt is required for {stage}")
    for file, sha in read_json(receipts[0])["artifacts"].items():
        verified(receipts[0].parent / file, sha)
    return receipts[0].parent


def totals(instances, powers):
    unmatched = instances - powers.keys()
    if unmatched:
        raise ValueError(f"OpenSTA power absent for {len(unmatched)} matched instances: {sorted(unmatched)[:4]}")
    return tuple(math.fsum(powers[name][i] for name in instances) for i in range(4))


def node_probabilities(context, side, samples):
    width = context.networks[side].width
    forms = [
        ("input", f"bit{i}", 1 << i, 0) for i in range(width)
    ] + [
        ("rtl_xor", name, mask, 0) for name, mask in context.networks[side].masks.items()
    ] + [
        ("mapped_parity", name, mask, inv) for name, (mask, inv) in context.linear["D1"][side].items()
    ]
    return [{"network": domain, "node": name, "coefficient_hex": f"{mask:x}", "inverted": inv,
             "AI_ones": sum(parity(mask, x) ^ inv for x in samples["AI"]),
             "IA_ones": sum(parity(mask, x) ^ inv for x in samples["IA"])}
            for domain, name, mask, inv in forms]


def observe(context, stage):
    replay = replay_directory(stage)
    observations = {}
    for name in CONTRACT["screen"][stage]:
        trace, records, metadata = context.archive.trace(name, context.controls)
        useful = sum(count for op, count in metadata["operations"].items() if op != IDLE)
        duration = metadata["window_ps"]
        d1 = records["D1"][0]
        powers = instance_power(replay, name, d1)
        classifications = {}
        for label, route in context.routes.items():
            stats = switching(route, context.linear[label], records[label][2], duration, trace,
                              label == "D1", standby=context.standby if label == "D1" else None)
            classifications[label] = [
                {"group": group, "side": side, "transition": label, **metrics}
                for (group, side, label), metrics in sorted(stats.items())
            ]
        summaries = {}
        route = context.routes["D1"]
        for side in SIDES:
            operands, bins = boundaries(trace, side)
            nodes = node_probabilities(context, side, operands)
            n = bins["AI"] + bins["IA"]
            combined = BoundaryCost.from_words(chain.from_iterable(operands.values()), weights(context, side))
            reduction = HALF_V_SQUARED * (combined(0) - combined.independent_lower_bound)
            net_names = context.linear["D1"][side]
            parity_instances = {route.driver[net][0] for net in net_names}
            affected = {route.driver[net][0] for net, (_, domain, _) in route.cones(context.linear["D1"]).items()
                        if domain == side}
            current = totals(parity_instances, powers)
            affected_pwr = totals(affected, powers)
            summaries[side] = {
                "events": dict(bins), "boundary_frequency": n / sum(bins.values()),
                "mean_boundary_input_p1": average_probability(nodes, "input", n),
                "mean_boundary_xor_p1": average_probability(nodes, "rtl_xor", n),
                "zero_boundary_switch_proxy_pj": HALF_V_SQUARED * combined(0),
                "independent_avoidable_switch_proxy_pj": reduction,
                "independent_avoidable_total_percent": (100 * reduction / (d1["total_w"] * duration)),
                "parity_cone_method_b_w": current[3],
                "parity_cone_method_b_total_percent": 100 * current[3] / d1["total_w"],
                "all_affected_method_b_w": affected_pwr[3],
                "all_affected_method_b_ceiling_percent": 100 * affected_pwr[3] / d1["total_w"],
                "local_screen_ceiling_percent": (100 * (current[0] + current[2]) / d1["total_w"]
                                                   + 100 * reduction / (d1["total_w"] * duration)),
                "mapped_linear_nets": len(net_names),
                "node_probabilities": nodes,
            }
        observations[name] = {
            "trace": trace, "completed_useful": useful, "metadata": metadata, "side": summaries,
            "modeled_controls": {label: model for label, (model, _, _) in records.items()},
            "method_b_receipts": {label: path for label, (_, path, _) in records.items()},
            "observed_switching": classifications,
        }
        if name == "idle":
            _, estimated = context.standby[0](0)
            instances = {route.driver[net][0] for net in context.standby[2]}
            opensta_idle = totals(instances, powers)[2]
            observations[name]["standby_validation"] = {
                "d1_combinational_cells": len(instances), "liberty_evaluator_w": estimated,
                "opensta_replay_w": opensta_idle, "relative_error": abs(estimated - opensta_idle) / estimated,
            }
            if not math.isclose(estimated, opensta_idle, rel_tol=1e-5):
                raise ValueError("D1 clocked idle downstream leakage disagrees with independent evaluator")
        print(f"{stage}: {name} matched", flush=True)
    return observations


def average_probability(nodes, domain, count):
    group = [n for n in nodes if n["network"] == domain]
    return sum(row["AI_ones"] + row["IA_ones"] for row in group) / (len(group) * count) if count else None


def compare(context, cases, candidates):
    side = "decoder"
    masks = context.networks[side].node_masks
    weighted = weights(context, side)
    rows = []
    for workload, observation in cases.items():
        trace = observation["trace"]
        parent = observation.get("modeled_controls", {}).get("D1", {})
        zero_inputs, zero_xor, zero_weighted = transition_totals(trace, side, "B0", 0, masks, weighted)
        useful = sum(row[0] != IDLE for row in trace)
        for row in candidates:
            ident = row["candidate_id"]
            if ident == "B8":
                continue
            clamp = int(row["clamp_hex"], 16) if row["clamp_hex"] is not None else None
            inputs, xor, cap_pj = transition_totals(trace, side, ident, clamp, masks, weighted)
            savings = zero_weighted - cap_pj
            rows.append({
                "workload": workload, "candidate_id": ident, "clamp_hex": row["clamp_hex"],
                "completed_useful": useful, "input_edges": inputs, "internal_rtl_xor_edges": xor,
                "input_reduction_vs_zero_percent": 100 * (zero_inputs - inputs) / zero_inputs if zero_inputs else None,
                "xor_reduction_vs_zero_percent": 100 * (zero_xor - xor) / zero_xor if zero_xor else None,
                "matched_parity_switching_proxy_pj": cap_pj,
                "parity_switching_reduction_vs_zero_percent": 100 * savings / zero_weighted if zero_weighted else None,
                "parity_proxy_pj_saved_per_op": savings / useful if useful else None,
                "proxy_saving_fraction_of_parent_total_percent": (
                    100 * savings / (parent["energy_pj"] * useful) if parent.get("energy_pj") is not None else None),
                "boundary_AI_operands": boundaries(trace, side)[1]["AI"],
                "boundary_IA_operands": boundaries(trace, side)[1]["IA"],
            })
    return rows


def controls_for_boundary_bias(trace):
    # Two held-out diagnostic permutations. Preserve the operation schedule,
    # the payload multiset, errors and encoder stimulus. Change only which
    # clean decoder payloads meet the ends of the blocked read run.
    clean = [i for i, row in enumerate(trace) if row[0] == "read_clean"]
    endpoints = [i for i in clean if i == 0 or i == len(trace) - 1
                 or not (active("decoder", trace[i - 1][0]) and active("decoder", trace[i + 1][0]))]
    paired = {}
    for bit in (0, 1):
        result = list(trace)
        interior = iter(i for i in clean if i not in endpoints and (trace[i][2] & 1) == bit)
        for boundary in endpoints:
            if result[boundary][2] & 1 != bit:
                swap = next(interior)
                left, right = result[boundary], result[swap]
                result[boundary], result[swap] = (*left[:2], right[2]), (*right[:2], left[2])
        assert [row[:2] for row in result] == [row[:2] for row in trace]
        assert Counter((row[0], row[2]) for row in result) == Counter((row[0], row[2]) for row in trace)
        paired[f"diagnostic_boundary_clean_lsb_{bit}"] = {"trace": result}
    return paired


def execute(stage):
    check_campaign()
    context_data = context()
    selection = SCREEN_RAW / "selection.json"
    result = SCREEN_RAW / f"{stage}.json"
    with worker_lock(RAW, "screen"):
        SCREEN_RAW.mkdir(exist_ok=True)
        if result.exists() and (stage == "held_out" or selection.is_file()):
            print(result)
            return
        if stage == "held_out" and not selection.is_file():
            raise ValueError("Freeze development constants before held-out testing")
        if stage == "development" and selection.is_file():
            raise ValueError("Development is already frozen. Preserve the selection receipt.")
        if stage == "development":
            invalid = {"status": "EXCLUDED", "reason": "First pass consumed the trace iterator before counting "
                       "inactive cycles. No held-out candidate report was produced.",
                       "artifacts": {name: digest(RAW / name) for name in ("development.json", "selection.json")
                                     if (RAW / name).exists()}}
            disposition = SCREEN_RAW / "superseded_pass.json"
            if not disposition.exists():
                write_json(disposition, invalid)
            # Number each attempt so compile/simulation failures remain inspectable.
            attempt = next(RAW / f"rtl-check-{i:02d}" for i in range(1, 10)
                           if not (RAW / f"rtl-check-{i:02d}").exists())
            coefficients = verify_rtl(context_data.archive, context_data.networks,
                                      context_data.controls["D1"]["rtl"], attempt)
        cases = observe(context_data, stage)
        if stage == "development":
            interleaved, blocked = (cases[name]["trace"] for name in ("mix_interleaved", "mix_blocked"))
            if Counter(interleaved) != Counter(blocked):
                raise ValueError("Interleaved versus blocked comparison has a different transaction population")
            candidates, inactive = candidate_selection(context_data.archive, (c["trace"] for c in cases.values()),
                                                       weights(context_data, "decoder"), context_data.standby[0])
            record = {"candidates": candidates, "inactive_cycles": inactive, "optimizer_check": optimizer_check(),
                      "coefficients": coefficients,
                      "rtl_artifacts": {f.relative_to(RAW).as_posix(): digest(f)
                                        for f in sorted(attempt.iterdir()) if f.is_file()},
                      "parent_manifest_sha256": digest(MANIFEST),
                      "development_workloads": {name: case["metadata"]["logical_workload_sha256"]
                                                for name, case in cases.items()},
                      "analysis_source_sha256": {name: digest(HERE / name) for name in (
                          "evidence.py", "liberty.py", "mapped.py", "optimize.py", "screen.py")},
                      "codeword_width": context_data.archive.code.n,
                      "mapped_leakage_cells": context_data.standby[1]}
        else:
            record = read_json(selection)
            for file, key in record["analysis_source_sha256"].items():
                verified(HERE / file, key)
            candidates = record["candidates"]
            blocked, _, _ = context_data.archive.trace("mix_blocked", context_data.controls)
            cases.update(controls_for_boundary_bias(blocked))
        comparisons = compare(context_data, cases, candidates)
        for case in cases.values():
            del case["trace"]
        compiled = {"observations": cases, "comparison": comparisons}
        if result.exists() and read_json(result) != compiled:
            raise ValueError("Previous incomplete development receipt disagrees")
        if not result.exists():
            write_json(result, compiled)
        if stage == "development":
            write_json(selection, record | {"development_sha256": digest(result)})
        print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("development", "held_out"))
    execute(parser.parse_args().stage)
