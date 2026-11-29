"""Bounded isolation-vector screening on one frozen workload profile."""

from dataclasses import dataclass
import math
import random

from evidence import CONTRACT, PERIOD_PS, boundaries, parity, sequence
from mapped import HALF_V_SQUARED


@dataclass(frozen=True)
class BoundaryCost:
    count: int
    terms: tuple

    @classmethod
    def from_words(cls, words, weights):
        words = tuple(words)
        return cls(len(words), tuple((mask, weight, sum(parity(mask, x) for x in words))
                                     for mask, weight in weights))

    def __call__(self, c):
        return math.fsum(w * (self.count - n if parity(mask, c) else n) for mask, w, n in self.terms)

    @property
    def independent_lower_bound(self):
        return math.fsum(w * min(n, self.count - n) for _, w, n in self.terms)


def majority(words, width):
    return sum((sum(word >> i & 1 for word in words) * 2 > len(words)) << i for i in range(width))


def local_search(score, width, starts, *, seed, budget):
    """Count all evaluations, including repeated points and equal-cost trials."""
    rng = random.Random(seed)
    starts = [*starts, *(rng.getrandbits(width) for _ in range(12 - len(starts)))]
    best = None
    iterations = 0
    for restart, word in enumerate(starts):
        steps = budget // len(starts) + (restart < budget % len(starts))
        if not steps:
            raise ValueError("Budget cannot cover all declared restarts")
        value = score(word)
        iterations += 1
        order = list(range(width))
        for step in range(steps - 1):
            index = step % width
            if index == 0:
                rng.shuffle(order)
            trial = word ^ (1 << order[index])
            candidate = score(trial)
            iterations += 1
            if (candidate, trial) < (value, word):
                word, value = trial, candidate
        best = min(best, (value, word)) if best is not None else (value, word)
    return best[1], best[0], iterations


def optimizer_check():
    weights = ((1, 4), (2, 3), (3, 2), (5, 1), (10, 3), (15, 8))
    words = (0, 3, 4, 5, 9, 9, 10, 12, 12, 15)
    cost = BoundaryCost.from_words(words, weights)
    for width, encode in ((4, lambda x: x), (3, lambda x: x | ((x.bit_count() & 1) << 3))):
        objective = lambda word: cost(encode(word))
        word, best, used = local_search(objective, width, [0, (1 << width) - 1], seed=17, budget=144)
        assert (score := objective(word)) == best == min(objective(x) for x in range(1 << width))
        assert used == 144 and score >= cost.independent_lower_bound
    # Nonzero linear forms on a fully uniform domain have identical costs.
    uniform = BoundaryCost.from_words(range(16), weights)
    assert len({uniform(word) for word in range(16)}) == 1
    return {"tiny_exhaustive_domains": [16, 8], "uniform_vectors": 16, "status": "PASS"}


def candidate_selection(archive, traces, weights, standby):
    code = archive.code
    traces = tuple(traces)
    words = tuple(word for trace in traces for operands in boundaries(trace, "decoder")[0].values()
                  for word in operands)
    transition = BoundaryCost.from_words(words, weights)
    inactive_cycles = sum(not row[0] for trace in traces for row in trace_states(trace, "decoder"))
    inactive_ps = inactive_cycles * PERIOD_PS
    if not inactive_ps:
        raise ValueError("The declared development profile must include inactive decoder cycles")
    mean = majority(words, code.n)
    ones = (1 << code.n) - 1
    zero = 0
    rows = {
        "B0": ("zero clamp", zero, None, 0),
        "B1": ("one clamp", ones, None, 0),
        "B2": ("per-input majority", mean, None, 0),
        "B3": ("retention", None, None, 0),
        "D0": ("unisolated", None, None, 0),
        "B8": ("ACT-style selection on admitted implementations", None, None, 0),
    }
    def transition_pj(c):
        return transition(c) * HALF_V_SQUARED

    def leakage(c):
        return standby(c)[1]

    def joint(c):
        return transition_pj(c) + leakage(c) * inactive_ps

    seed, budget = (CONTRACT["screen"][name] for name in ("search_seed", "search_evaluations_per_objective"))
    tasks = (
        ("B4", "unconstrained transition", False, transition_pj),
        ("B5", "unconstrained minimum leakage", False, leakage),
        ("B6", "unconstrained joint transition and idle", False, joint),
        ("B7", "codeword-constrained transition", True, transition_pj),
        ("C1", "codeword-constrained joint transition and idle", True, joint),
    )
    for ident, label, constrained, score in tasks:
        width = code.k if constrained else code.n
        encode = code.encode if constrained else lambda value: value
        seeds = [0, (1 << width) - 1, code.payload(mean) if constrained else mean]
        word, value, used = local_search(lambda value: score(encode(value)), width, seeds,
                                         seed=seed, budget=budget)
        rows[ident] = (label, encode(word), value, used)
    results = []
    for ident, (label, clamp, objective, used) in rows.items():
        syndrome = None if clamp is None else sum(parity(mask, clamp) << bit for bit, mask in enumerate(
            weights_for_syndrome(code)))
        results.append({
            "candidate_id": ident, "objective": label, "clamp_hex": None if clamp is None else f"{clamp:018x}",
            "check_syndrome_hex": None if syndrome is None else f"{syndrome:02x}",
            "valid_codeword": None if syndrome is None else syndrome == 0,
            "evaluations": used, "objective_value": objective,
            "objective_unit": "W" if ident == "B5" else "pJ" if used else None,
            "development_transition_proxy_pj": None if clamp is None else transition_pj(clamp),
            "development_conditional_leakage_w": None if clamp is None else leakage(clamp),
            "development_joint_proxy_pj": None if clamp is None else joint(clamp),
            "development_transition_lower_bound_pj": transition.independent_lower_bound * HALF_V_SQUARED,
            "development_gap_above_transition_lower_bound_pj": (
                None if clamp is None else transition_pj(clamp) - transition.independent_lower_bound * HALF_V_SQUARED),
        })
    return results, inactive_cycles


def weights_for_syndrome(code):
    return tuple(sum((column >> row & 1) << bit for bit, column in enumerate(code.wire_columns))
                 for row in range(code.r))


def trace_states(trace, side):
    """Return tracked stimulus cycles plus the four drain states."""
    return sequence(trace, side)[1:]


def transition_totals(trace, side, identifier, clamp, masks, weights):
    previous = 0
    totals = [0, 0, 0.0]
    for enabled, operand in trace_states(trace, side):
        next_word = (operand if enabled or identifier == "D0" else
                     previous if identifier == "B3" else clamp)
        delta = previous ^ next_word
        totals[0] += delta.bit_count()
        totals[1] += sum(parity(mask, delta) for mask in masks)
        totals[2] += math.fsum(w for mask, w in weights if parity(mask, delta)) * HALF_V_SQUARED
        previous = next_word
    return tuple(totals)
