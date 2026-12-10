"""Matched development and held-out workload fixtures."""

from collections import Counter
from dataclasses import dataclass
import hashlib
import random

from common import CONTRACT, digest
from scripts.gate04.generate_traces import splitmix64

PAIR = "pair_clean"
READ = "read_clean"
WRITE = "write_clean"
DATA_ERROR = "read_correct_data"
CHECK_ERROR = "read_correct_check"
DOUBLE = "read_detect_double"
IDLE = "idle"
OP_CLASSES = (READ, WRITE, DATA_ERROR, CHECK_ERROR, DOUBLE, IDLE)
MIX_CASES = ("mix_interleaved", "mix_blocked")
MIX_PATTERN = (READ, WRITE, READ, IDLE, DATA_ERROR, WRITE, READ, CHECK_ERROR,
               WRITE, READ, DOUBLE, IDLE, WRITE, READ, READ, IDLE)


def payloads(regime, seed, count, width=64):
    if regime == "uniform":
        for _ in range(count):
            seed, payload = splitmix64(seed)
            yield payload & ((1 << width) - 1)
        return
    rng = random.Random(seed)
    word = rng.getrandbits(width)
    for index in range(count):
        if regime == "correlated":
            lane = rng.getrandbits(8)
            pattern = sum(lane << bit for bit in range(0, width, 8))
            word = (pattern ^ (index // 8)) & ((1 << width) - 1)
        elif regime == "low_hd":
            word ^= sum(1 << bit for bit in rng.sample(range(width), 3))
        else:
            raise ValueError(f"Unknown payload regime {regime}")
        yield word


def development_batches(count=96, width=64):
    return tuple(tuple(payloads(name, seed, count, width))
                 for name, seed in CONTRACT["workloads"]["development"].items())


@dataclass(frozen=True)
class Transaction:
    operation: str
    encoder_data: int
    decoder_data: int
    fault_coordinates: tuple[int, ...] = ()


def workload(code, name, count=None, *, exclusive=False):
    count = CONTRACT["workloads"]["power_trace_operations"] if count is None else count
    development = CONTRACT["workloads"]["development"]
    held_out = CONTRACT["workloads"]["held_out"]
    if name in development:
        regime, seed = name, development[name]
    elif name in OP_CLASSES or name in MIX_CASES:
        regime, seed = "uniform", 460211
    else:
        regime = {"read_dominated": "uniform", "write_dominated": "correlated", "bursty": "low_hd"}[name]
        seed = held_out[name]
    encoder = payloads(regime, seed, count, code.k)
    decoder = (payloads(regime, seed, count, code.k) if not exclusive and name == "uniform"
               else payloads(regime, seed ^ 0xD1EA, count, code.k))
    rng = random.Random(seed ^ 0xB7C2)
    transactions = []
    for index, (left, right) in enumerate(zip(encoder, decoder)):
        if name in OP_CLASSES:
            op = name
        elif name in MIX_CASES:
            op = MIX_PATTERN[index % len(MIX_PATTERN)]
        elif name in held_out:
            if name == "bursty":
                op = IDLE if index % 40 >= 9 else READ if index % 3 else WRITE
            else:
                draw = rng.random()
                op = IDLE if draw < 0.2 else READ if ((draw < 0.88) == (name == "read_dominated")) else WRITE
            # Synthetic stress, independent of the field incidence of faults.
            if op == READ and index % 29 < 3:
                op = (DATA_ERROR, CHECK_ERROR, DOUBLE)[index % 29]
        else:
            op = (READ if index % 2 else WRITE) if exclusive else PAIR
        if not exclusive and name != IDLE:
            if op == IDLE:
                op = PAIR
            elif op in (READ, WRITE):
                op = PAIR
        if op == DATA_ERROR:
            coords = (rng.randrange(code.k),)
        elif op == CHECK_ERROR:
            coords = (code.k + rng.randrange(code.r),)
        elif op == DOUBLE:
            coords = tuple(rng.sample(range(code.n), 2))
        else:
            coords = ()
        # During idle, also keep a quiet-clock control and exercise noisy buses
        # under held-out bursty traffic with the same operation schedule.
        if op == IDLE and name not in held_out:
            left, right = 0, 0
        transactions.append(Transaction(op, left, right, coords))
    if name == "mix_blocked":
        transactions.sort(key=lambda row: OP_CLASSES.index(row.operation))
    yield from transactions


def materialize(code, trace, out, period_ps, exclusive):
    """Write independent reference vectors and an exact primary-port waveform."""
    vectors = []
    stim = []
    operations = Counter()
    schedule = hashlib.sha256()
    transitions = Counter()
    previous = None
    for row in trace:
        op = row.operation
        if previous is not None:
            transitions[f"{previous}:{op}"] += 1
        previous = op
        operations[op] += 1
        schedule.update(f"{op},{row.encoder_data:x},{row.decoder_data:x},{row.fault_coordinates}\n".encode())
        valid, write = op != IDLE, op == WRITE
        word = code.encode(row.decoder_data)
        for position in row.fault_coordinates:
            word ^= 1 << code.wire_positions[position]
        flags = (int(bool(row.fault_coordinates)) << 2) | (
            2 if len(row.fault_coordinates) == 1 else 1 if len(row.fault_coordinates) == 2 else 0)
        expected = code.payload(word) if len(row.fault_coordinates) == 2 else row.decoder_data
        fields = ((valid, 1), (write, 1), (row.encoder_data, code.k), (word, code.n),
                  (code.encode(row.encoder_data), code.n), (expected, code.k), (flags, 3))
        packed = 0
        for value, width in fields:
            packed = (packed << width) | value
        vectors.append(f"{packed:0{(2 * code.k + 2 * code.n + 8) // 4}x}\n")
        stim.append((1, int(valid), int(write), row.encoder_data, word))
    ports = [("rst_ni", 1), ("valid_i", 1), ("write_i", 1), ("enc_data_i", code.k),
             ("dec_codeword_i", code.n)]
    write_vcd(out, stim, ports, period_ps, exclusive)
    path = out / "vectors.hex"
    path.write_text("".join(vectors), encoding="ascii", newline="\n")
    pairs = len(stim) - operations[IDLE] if not exclusive else 0
    return {
        "stimulus_cycles": len(stim), "operations": dict(operations), "transition_counts": dict(transitions),
        "logical_workload_sha256": schedule.hexdigest(), "vector_sha256": digest(path),
        "window_ps": (len(stim) + 4) * period_ps, "utilization": 1 - operations[IDLE] / len(stim),
        "expected_writes": operations[WRITE] if exclusive else pairs,
        "expected_reads": (len(stim) - operations[IDLE] - operations[WRITE]) if exclusive else pairs,
        "period_ps": period_ps, "expected_pairs": pairs if not exclusive else None,
    }


def write_vcd(out, stim, ports, period, exclusive):
    with (out / "primary.vcd").open("w", encoding="ascii", newline="\n") as stream:
        stream.write("$timescale 1ps $end\n$scope module p3_primary $end\n$var wire 1 ! clk_i $end\n")
        active = [(i, name, width, chr(34 + i)) for i, (name, width) in enumerate(ports)
                  if exclusive or name != "write_i"]
        for _, name, width, key in active:
            suffix = f" [{width - 1}:0]" if width > 1 else ""
            stream.write(f"$var wire {width} {key} {name}{suffix} $end\n")
        stream.write("$upscope $end\n$enddefinitions $end\n")
        previous = None
        for cycle, values in enumerate(stim + [(1, 0, 0, 0, 0)] * 4):
            stream.write(f"#{cycle * period}\n0!\n")
            for index, _, width, key in active:
                if previous is None or previous[index] != values[index]:
                    signal = f"{values[index]}{key}" if width == 1 else f"b{values[index]:b} {key}"
                    stream.write(signal + "\n")
            stream.write(f"#{cycle * period + period // 2}\n1!\n")
            previous = values
        stream.write(f"#{(len(stim) + 4) * period}\n0!\n")
