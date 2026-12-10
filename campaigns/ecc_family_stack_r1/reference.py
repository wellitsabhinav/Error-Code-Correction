"""Exact binary code definitions and deterministic encoded-memory fault streams."""

from fractions import Fraction
from functools import lru_cache, reduce
import hashlib
from itertools import combinations
from operator import xor

from layout import CANDIDATES, CONTRACT
from codeforge.gf2 import generator_row_masks, matrix_columns_as_ints, rank
from green_ecc_phy.bch import primitive_bch_systematic
from green_ecc_phy.matrices import hsiao_odd_column


TEST = CONTRACT["verification"]
FILL_PATTERNS = ("zero", "ones", "checkerboard", "hashed")
MASK_WEIGHTS = (0, 1, 2)
WORD_CAPACITY = 64
POLAR_LOWER_MASKS = tuple(sum(1 << i for i in range(128) if not i & (1 << stage)) for stage in range(7))


def polar_transform(word):
    for stage, lower in enumerate(POLAR_LOWER_MASKS):
        word ^= (word >> (1 << stage)) & lower
    return word


@lru_cache(maxsize=1)
def information():
    reliability = [Fraction(1, 2)]
    for _ in range(7):
        reliability = [child for z in reliability for child in (2 * z - z * z, z * z)]
    info = tuple(sorted(sorted(range(128), key=lambda i: (reliability[i], i))[:64]))
    frozen = ((1 << 128) - 1) ^ sum(1 << i for i in info)
    if frozen != int(CANDIDATES["polar128"]["frozen_mask_hex"], 16):
        raise ValueError("The exact BEC construction disagrees with the RTL contract")
    if any(not (frozen >> bit & 1) for bit in (0, 1, 2, 4, 8, 16, 32, 64)):
        raise ValueError("Missing polar frozen-bit locator anchors")
    return info


@lru_cache(maxsize=None)
def matrices(name):
    if name == "polar128":
        info = information()
        frozen = [i for i in range(128) if i not in info]
        return ([[int((row & col) == row) for col in range(128)] for row in frozen],
                [[int((row & col) == col) for col in range(128)] for row in info])
    if name == "bch78":
        definition = primitive_bch_systematic(m=7, t=2, primitive_polynomial=0x83, shortened_k=64)
    else:
        definition = hsiao_odd_column()
    return definition["H"], definition["G"]


@lru_cache(maxsize=None)
def code_parts(name):
    h, g = matrices(name)
    columns = matrix_columns_as_ints(h)
    payload = generator_row_masks(g)
    return columns, payload


@lru_cache(maxsize=4096)
def encode(name, payload):
    rows = code_parts(name)[1]
    return reduce(xor, (row for i, row in enumerate(rows) if payload >> i & 1), 0)


def syndrome(columns, word):
    answer = 0
    while word:
        bit = word & -word
        answer ^= columns[bit.bit_length() - 1]
        word ^= bit
    return answer


def masks(n, weight):
    for positions in combinations(range(n), weight):
        yield sum(1 << bit for bit in positions)


@lru_cache(maxsize=None)
def locator(name):
    spec = CANDIDATES[name]
    columns = code_parts(name)[0]
    result = {}
    for weight in range(spec["correction_radius"] + 1):
        for mask in masks(len(columns), weight):
            value = syndrome(columns, mask)
            if value in result:
                raise ValueError(f"Collision inside the declared correction radius for {name}")
            result[value] = mask
    return result


def decode(name, received):
    columns = code_parts(name)[0]
    status = syndrome(columns, received)
    mask = locator(name).get(status)
    corrected = received ^ mask if mask is not None else received
    if name == "polar128":
        estimated = polar_transform(corrected)
        payload = sum((estimated >> bit & 1) << i for i, bit in enumerate(information()))
    else:
        payload = corrected & ((1 << WORD_CAPACITY) - 1)
    return payload, 0 if status == 0 else 5 if mask is None else 6


def prove_codes():
    results = {}
    for name, spec in CANDIDATES.items():
        h, g = matrices(name)
        columns, rows = code_parts(name)
        n = spec["word_bits"]
        if len(columns) != n or len(g) != 64 or rank(h) != n - 64 or rank(g) != 64:
            raise ValueError(f"Invalid matrix ranks for {name}")
        if any(syndrome(columns, row) != 0 for row in rows):
            raise ValueError(f"Encoder basis fails the parity checks for {name}")
        locations = locator(name)
        doubles = tuple(masks(n, 2))
        if spec["double_service"] == "DETECT":
            if any(syndrome(columns, error) in locations for error in doubles):
                raise ValueError(f"A double-error syndrome escapes detection for {name}")
        if name == "polar128":
            distance = min(row.bit_count() for row in rows)
            witness = next(row for row in rows if row.bit_count() == distance)
        else:
            pair_syndromes = {}
            witness = None
            for mask in doubles:
                key = syndrome(columns, mask)
                if name == "hsiao" and key in pair_syndromes:
                    witness = mask ^ pair_syndromes[key]
                    break
                pair_syndromes[key] = mask
            if name == "bch78":
                witness = next(pair_syndromes[syndrome(columns, triple)] ^ triple for triple in masks(n, 3)
                               if syndrome(columns, triple) in pair_syndromes)
            distance = 4 if name == "hsiao" else 5
        if witness is None or witness.bit_count() != distance or syndrome(columns, witness) != 0:
            raise ValueError(f"Missing distance witness for {name}")
        results[name] = {"n": n, "k": 64, "distance": distance, "distance_witness_hex": f"{witness:x}",
                         "clean": 1, "single_correction": n, "weight_two_masks": len(doubles),
                         "double_service": spec["double_service"]}
    return results


def filled_payload(pattern, index=0):
    if pattern == "hashed":
        source = f"{TEST['seed']}:{index}".encode("ascii")
        return int.from_bytes(hashlib.sha256(source).digest()[:8], "big")
    return {"zero": 0, "ones": (1 << 64) - 1, "checkerboard": 0xAA55AA55AA55AA55}[pattern]


def line(name, encoder_data, decoder_word, expected_data, flags, check=1):
    return f"{encoder_data:016x} {encode(name, encoder_data):032x} {decoder_word:032x} {expected_data:016x} {flags:x} {check:d}\n"


def injection_vectors(name):
    n = CANDIDATES[name]["word_bits"]
    double_flags = 6 if CANDIDATES[name]["double_service"] == "CORRECT" else 5
    for index, pattern in enumerate(FILL_PATTERNS):
        stored_data = filled_payload(pattern, index)
        word = encode(name, stored_data)
        for weight, flags in zip(MASK_WEIGHTS, (0, 6, double_flags)):
            for mask in masks(n, weight):
                yield line(name, stored_data, word ^ mask, stored_data, flags)
        for bit in range(n - 2):
            burst = 7 << bit
            yield line(name, stored_data, word ^ burst, stored_data, 0, check=0)
        for i in range(n):
            a, b, c = i, (i + 11) % n, (i + 37) % n
            yield line(name, stored_data, word ^ ((1 << a) | (1 << b) | (1 << c)), stored_data, 0, check=0)


def workload_vectors(name, operation):
    n = CANDIDATES[name]["word_bits"]
    w = {"single": 1, "double": 2}.get(operation, 0)
    flags = 6 if w == 1 or (w == 2 and CANDIDATES[name]["double_service"] == "CORRECT") else 5 if w else 0
    for index in range(TEST["measured_cycles"]):
        value = filled_payload("hashed", index)
        e = value if operation == "encode" else 0
        d = value if operation in ("clean", "single", "double") else 0
        if operation == "idle_pattern":
            e = d = filled_payload("checkerboard")
        p = index % n
        q = (p + 1 + (index * 17) % (n - 1)) % n
        mask = ((1 << p) if w else 0) | ((1 << q) if w == 2 else 0)
        yield line(name, e, encode(name, d) ^ mask, d, flags)
