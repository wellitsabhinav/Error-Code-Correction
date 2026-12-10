"""Generate, screen and budget the fixed concurrent-service design space."""

from dataclasses import dataclass
import hashlib
import json
import random

from common import CONTRACT
from matrix import candidates, transition_signatures
from rtl import Candidate, construct, emit
from workload import development_batches

SEARCH = CONTRACT["search"]
GRAPH_MODES = ("direct", "cse", "activity")
LOCATORS = ("compare", "factored")


@dataclass
class Space:
    codes: dict
    candidates: dict
    features: dict
    anchors: dict


def analyze(candidate, batches, registers):
    code = candidate.code
    encoded = [[sum((word >> pos & 1) << i for i, pos in enumerate(code.wire_positions))
                for word in (code.encode(p) for p in batch)] for batch in batches]
    left = candidate.encoder.metrics([transition_signatures(batch, code.k) for batch in batches])
    right = candidate.syndrome.metrics([transition_signatures(batch, code.n) for batch in encoded])
    clicks = [a + b for a, b in zip(left["weighted_transition_counts"], right["weighted_transition_counts"])]
    shared_xors = 0
    if candidate.architecture == "shared":
        shared_xors = left["xor_count"]
    mux_bits = code.k if candidate.architecture == "shared" else 0
    isolate = code.k + code.n if candidate.architecture in ("isolated", "shared") else 0
    return {
        "candidate_id": candidate.identity, "code_id": code.code_id, "matrix_sha256": code.matrix_id,
        "graph": candidate.graph, "locator": candidate.locator, "architecture": candidate.architecture,
        "syndrome_basis": candidate.basis, "graph_sha256": hashlib.sha256(json.dumps(
            (candidate.encoder.gates, candidate.encoder.outputs, candidate.syndrome.gates,
             candidate.syndrome.outputs)).encode()).hexdigest(),
        "graph_xor_count": left["xor_count"] + right["xor_count"] - shared_xors,
        "graph_xor_depth": max(left["xor_depth"], right["xor_depth"]),
        "max_fanout": max(left["max_fanout"], right["max_fanout"]),
        "reconvergent_nodes": left["reconvergent_nodes"] + right["reconvergent_nodes"],
        "shared_xor_nodes": left["shared_xor_nodes"] + right["shared_xor_nodes"] + shared_xors,
        "weighted_transitions_by_workload": dict(zip(CONTRACT["workloads"]["development"], clicks)),
        "switching_proxy": sum(value / (len(batch) - 1) for value, batch in zip(clicks, batches)) / len(clicks),
        "rtl_register_bits": registers, "clocked_bits_before_mapping": registers,
        "estimated_mux_bits": mux_bits, "estimated_isolated_operand_bits": isolate,
        "latency_cycles": candidate.latency, "echo_latency_cycles": 1, "initiation_interval": 1,
        "evidence_class": "GF2_GRAPH_PROXY", "operation_boundary": (
            "EXCLUSIVE_CODEC" if candidate.exclusive else "CONCURRENT_CODEC"),
    }


def enumerate_space():
    batches = development_batches()
    matrices = candidates(64, batches, SEARCH["candidate_budget"] // 6, SEARCH["matrix_graph_seed"])
    codes = {code.code_id: code.properties() for code in matrices}
    features, space = {}, {}
    for code in matrices:
        for mode in GRAPH_MODES:
            plain = construct(code, mode, "compare", batches)
            for candidate in (plain, Candidate(code, mode, "factored", plain.encoder, plain.syndrome)):
                ident = candidate.identity
                _, registers = emit(candidate)
                features[ident] = analyze(candidate, batches, registers)
                space[ident] = candidate
    anchors = {short: next(ident for ident, candidate in space.items() if candidate.code.name == name
                           and candidate.graph == mode and candidate.locator == "compare")
               for short, name, mode in (
                   ("B0_generated", "extended_hamming", "direct"),
                   ("B1_B2", "hsiao_minimum_weight", "direct"),
                   ("B3", "hsiao_row_balanced", "direct"),
                   ("B4", "ghosh_inspired_assignment", "direct"),
                   ("B5", "hsiao_row_balanced", "cse"),
               )}
    return Space(codes, space, features, anchors)


def cost(space, ident):
    row = space.features[ident]
    return (row["graph_xor_count"], row["graph_xor_depth"], row["max_fanout"], row["switching_proxy"])


def dominates(left, right):
    return all(a <= b for a, b in zip(left, right)) and any(a < b for a, b in zip(left, right))


def nondominated(values):
    return [ident for ident, objectives in values.items()
            if not any(dominates(other, objectives) for name, other in values.items() if ident != name)]


def balanced_rank(values):
    """Minimize equal-normalized distance to the best observed proxy values."""
    axes = list(zip(*values.values()))
    ranges = [(min(axis), max(axis) - min(axis)) for axis in axes]
    return sorted(values, key=lambda ident: (
        sum((value - lower) / span for value, (lower, span) in zip(values[ident], ranges) if span), ident))


def initial_choices(space):
    eligible = list(space.features)
    budget = SEARCH["per_strategy_synthesis"]
    code_rank = sorted(space.codes, key=lambda ident: (
        space.codes[ident]["matrix_weight"], space.codes[ident]["max_row_weight"],
        space.codes[ident]["row_weight_variance"], ident))
    energy_code = min((ident for ident, f in space.features.items()
                       if f["graph"] == "direct" and f["locator"] == "compare"),
                      key=lambda ident: (space.features[ident]["switching_proxy"], ident))
    pool = {ident: cost(space, ident) for ident in eligible}
    frontier = nondominated(pool)
    best_balanced = balanced_rank({ident: pool[ident] for ident in frontier})
    seeds = []
    for ordered in (best_balanced, sorted(frontier, key=lambda i: (pool[i][0], pool[i][1], i)),
                    sorted(frontier, key=lambda i: (pool[i][3], pool[i][2], i))):
        seeds.append(next(i for i in ordered + best_balanced + eligible if i not in seeds))
    return {
        "S1": balanced_rank({i: pool[i] for i in eligible
                             if space.features[i]["code_id"] == code_rank[0]})[:budget],
        "S2": sorted((i for i in eligible if space.features[i]["code_id"] == space.features[energy_code]["code_id"]),
                     key=lambda i: (pool[i][3], pool[i][0], i))[:budget],
        "J1": seeds,
        "random": random.Random(SEARCH["random_search_seed"]).sample(sorted(eligible), budget),
    }


def mapped_tuple(space, ident, mapped):
    row = mapped[ident]
    slack = row["zero_wire_setup_hold_ns"]["max"]
    _, _, fanout, activity = cost(space, ident)
    area = row["mapped_area_um2"]
    return (area, -slack, activity, fanout)


def refine_joint(space, previous, mapped):
    """Use each mapped observation to rescale graph cost for the untested pool."""
    observations = [
        (ident, mapped_tuple(space, ident, mapped))
        for ident in previous if mapped[ident]["eligibility"] == "SCREENING_ONLY"
    ]
    remaining = {ident: cost(space, ident) for ident in space.features if ident not in previous}
    if not observations:
        return balanced_rank(remaining)[0]
    mapped_areas = [costs[0] for _, costs in observations]
    predicted = {}
    for ident, (xor, depth, fanout, activity) in remaining.items():
        same_family = [item for item in observations if space.features[item[0]]["graph"] == space.features[ident]["graph"]]
        base, values = min(same_family or observations, key=lambda item: (
            space.features[item[0]]["code_id"] != space.features[ident]["code_id"],
            abs(cost(space, item[0])[0] - xor), item[0]))
        base_xor, base_depth, _, _ = cost(space, base)
        # Anchor predictions to mapped area and slack while retaining graph objectives.
        # The slope is a search heuristic, not a calibrated cell-area or timing model.
        area_slope = 6 if min(mapped_areas) == max(mapped_areas) else 8
        predicted[ident] = (values[0] + area_slope * (xor - base_xor),
                            values[1] + 0.15 * (depth - base_depth), activity, fanout)
    front = nondominated(predicted)
    return balanced_rank({ident: predicted[ident] for ident in front})[0]


def choose_route(strategy, space, evaluated, mapped):
    eligible = [i for i in evaluated if mapped[i]["eligibility"] == "SCREENING_ONLY"
                and mapped[i]["zero_wire_setup_hold_ns"].get("max", -1) >= 0]
    if not eligible:
        return None
    if strategy == "S1":
        return min(eligible, key=lambda i: (mapped[i]["mapped_area_um2"], cost(space, i)[0], i))
    if strategy == "S2":
        return min(eligible, key=lambda i: (cost(space, i)[3], mapped[i]["mapped_area_um2"], i))
    values = {i: mapped_tuple(space, i, mapped) for i in eligible}
    front = nondominated(values)
    return balanced_rank({i: values[i] for i in front})[0]
