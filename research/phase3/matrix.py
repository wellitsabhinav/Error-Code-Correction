"""Systematic SECDED construction and exact codeword identities."""

from collections import Counter
from dataclasses import dataclass
from functools import cached_property
import hashlib
from itertools import combinations
import json
import random
from statistics import pvariance

from codeforge.gf2 import (encode_from_row_masks, generator_row_masks, rank,
                           syndrome_from_columns, systematic_matrices)


@dataclass(frozen=True)
class Code:
    name: str
    data_columns: tuple[int, ...]
    r: int
    data_positions: tuple[int, ...]
    check_positions: tuple[int, ...]
    hsiao: bool = True

    @property
    def k(self):
        return len(self.data_columns)

    @property
    def n(self):
        return self.k + self.r

    @property
    def columns(self):
        return self.data_columns + tuple(1 << i for i in range(self.r))

    @cached_property
    def matrix_id(self):
        return hashlib.sha256(bytes((self.r, *self.columns))).hexdigest()

    @cached_property
    def code_id(self):
        payload = json.dumps([self.matrix_id, self.data_positions, self.check_positions])
        return "code-" + hashlib.sha256(payload.encode()).hexdigest()[:20]

    @property
    def wire_positions(self):
        return self.data_positions + self.check_positions

    @cached_property
    def generator(self):
        return tuple(generator_row_masks(systematic_matrices(self.data_columns, self.r)[1]))

    @cached_property
    def wire_columns(self):
        columns = [0] * self.n
        for position, column in zip(self.wire_positions, self.columns):
            columns[position] = column
        return tuple(columns)

    def encode(self, data):
        canonical = encode_from_row_masks(data, self.generator)
        return sum((canonical >> i & 1) << wire for i, wire in enumerate(self.wire_positions))

    def payload(self, word):
        return sum((word >> wire & 1) << i for i, wire in enumerate(self.data_positions))

    def decode(self, word):
        syndrome = syndrome_from_columns(word, self.wire_columns)
        index = self.wire_columns.index(syndrome) if syndrome in self.wire_columns else None
        fixed = word if index is None else word ^ (1 << index)
        return self.payload(fixed), (bool(syndrome), index is not None, bool(syndrome) and index is None)

    def forms(self, basis="identity"):
        columns = tuple(transform(column, basis) for column in self.columns)
        return tuple(sum((column >> row & 1) << i for i, column in enumerate(columns))
                     for row in range(self.r))

    def validate(self):
        h, _ = systematic_matrices(self.data_columns, self.r)
        columns = set(self.columns)
        if (not 3 <= self.r <= 8 or rank(h) != self.r or len(columns) != self.n or 0 in columns
                or set(self.wire_positions) != set(range(self.n))
                or any(a ^ b in columns for a, b in combinations(self.columns, 2))
                or (self.hsiao and any(column.bit_count() % 2 != 1 for column in columns))):
            raise ValueError(f"Invalid SECDED matrix or codeword layout: {self.name}")
        if any(syndrome_from_columns(word, self.columns) for word in self.generator):
            raise ValueError(f"Encoding basis is outside the nullspace: {self.name}")

    def properties(self):
        self.validate()
        forms = self.forms()
        row_weights = [mask.bit_count() for mask in forms]
        overlap = [(a & b).bit_count() for a, b in combinations(forms, 2)]
        pair_syndromes = {a ^ b for a, b in combinations(self.columns, 2)}
        has_w4 = len(pair_syndromes) < self.n * (self.n - 1) // 2
        return {
            "code_id": self.code_id, "matrix_sha256": self.matrix_id, "construction": self.name,
            "n": self.n, "k": self.k, "matrix_rank": self.r, "matrix_weight": sum(row_weights),
            "row_weights": row_weights, "max_row_weight": max(row_weights),
            "row_weight_variance": pvariance(row_weights), "column_weights": dict(sorted(Counter(
                column.bit_count() for column in self.columns).items())),
            "row_overlap_max": max(overlap), "row_overlap_mean": sum(overlap) / len(overlap),
            "minimum_distance_lower_bound": 4, "minimum_distance_exact": 4 if has_w4 else None,
            "wire_data_positions": self.data_positions, "wire_check_positions": self.check_positions,
            "ordered_systematic_columns": self.columns,
        }


def check_bits(k):
    if not 1 <= k <= 120:
        raise ValueError("Supported payload widths are 1 through 120 bits")
    return next(r for r in range(3, 9) if k + r <= 1 << (r - 1))


def transform(column, basis):
    if basis == "identity":
        return column
    if basis == "parity_preserving":
        # Toggle rows 0 and 2 by row 1. Its own inverse preserves odd weights.
        return column ^ (0b101 if column & 0b010 else 0)
    raise ValueError(f"Unknown syndrome basis {basis}")


def systematic(name, columns, r):
    k = len(columns)
    return Code(name, tuple(columns), r, tuple(range(k)), tuple(range(k, k + r)))


def hamming(k):
    r = check_bits(k)
    check_mask = 1 << (r - 1)
    data_indices = tuple(p for p in range(1, k + r) if p & (p - 1))
    columns = tuple(p | ((1 ^ (p.bit_count() & 1)) * check_mask) for p in data_indices)
    checks = tuple((1 << b) - 1 for b in range(r - 1)) + (k + r - 1,)
    return Code("extended_hamming", columns, r, tuple(p - 1 for p in data_indices), checks, False)


def odd_columns(r):
    return sorted((c for c in range(1, 1 << r) if c.bit_count() >= 3 and c.bit_count() % 2),
                  key=lambda c: (c.bit_count(), c))


def minimum(k):
    r = check_bits(k)
    return systematic("hsiao_minimum_weight", odd_columns(r)[:k], r)


def balanced(k):
    r = check_bits(k)
    ordered = odd_columns(r)
    cutoff = ordered[k - 1].bit_count()
    chosen = [c for c in ordered if c.bit_count() < cutoff]
    options = {c for c in ordered if c.bit_count() == cutoff}
    if (k, r) == (64, 8):
        pattern = 0b00111101
        orbit = {(pattern << i | pattern >> (8 - i)) & 255 for i in range(8)}
        chosen.extend(sorted(orbit))
    else:
        counts = [sum(c >> i & 1 for c in chosen) for i in range(r)]
        while len(chosen) < k:
            column = min(options, key=lambda c: (sum(counts[i] for i in range(r) if c >> i & 1), c))
            chosen.append(column)
            options.remove(column)
            counts = [weight + (column >> i & 1) for i, weight in enumerate(counts)]
    return systematic("hsiao_row_balanced", chosen, r)


def transition_signatures(words, width):
    """Represent each input's time series of consecutive binary transitions."""
    differences = [current ^ previous for previous, current in zip(words, words[1:])]
    return tuple(sum((diff >> bit & 1) << time for time, diff in enumerate(differences))
                 for bit in range(width))


def xor_signature(mask, signatures):
    value = 0
    while mask:
        bit = mask & -mask
        value ^= signatures[bit.bit_length() - 1]
        mask ^= bit
    return value


def workload_assignment(code, batches, *, seed, steps=96):
    """Approximate trace-conditioned matrix search using deterministic swaps."""
    signatures = tuple(transition_signatures(batch, code.k) for batch in batches)
    order = sorted(range(code.k), key=lambda bit: (
        -sum(batch[bit].bit_count() for batch in signatures), bit))
    columns = list(code.data_columns)
    for i, column in zip(order, sorted(code.data_columns, key=lambda col: (col.bit_count(), col))):
        columns[i] = column

    def score(trial):
        masks = [sum((c >> row & 1) << bit for bit, c in enumerate(trial)) for row in range(code.r)]
        return sum(xor_signature(mask, batch).bit_count() for mask in masks for batch in signatures)

    rng = random.Random(seed)
    best = score(columns)
    for _ in range(steps):
        left, right = rng.sample(range(code.k), 2)
        columns[left], columns[right] = columns[right], columns[left]
        new = score(columns)
        if new < best:
            best = new
        else:
            columns[left], columns[right] = columns[right], columns[left]
    return systematic("ghosh_inspired_assignment", columns, code.r)


def candidates(k, batches, count, seed):
    """Bounded space with conventional, balanced, assigned and perturbed codes."""
    base = minimum(k)
    row_balanced = balanced(k)
    initial = (hamming(k), base, row_balanced, workload_assignment(row_balanced, batches, seed=seed))
    rng = random.Random(seed)
    unique = {code.matrix_id: code for code in initial}
    pool = odd_columns(base.r)
    for index in range(count * 4):
        if len(unique) >= count:
            break
        template = row_balanced if index % 2 else base
        columns = list(template.data_columns)
        if index % 4:
            for position in rng.sample(range(k), min(k, 1 + index % 7)):
                alternatives = [column for column in pool if column not in columns
                                and (index % 3 == 0 or column.bit_count() == columns[position].bit_count())]
                if alternatives:
                    columns[position] = rng.choice(alternatives)
        rng.shuffle(columns)
        code = systematic(f"hsiao_subset_{index:02d}", columns, base.r)
        unique.setdefault(code.matrix_id, code)
    if len(unique) != count:
        raise ValueError("Requested matrix pool exceeds this deterministic generator's diversity")
    return tuple(unique.values())
