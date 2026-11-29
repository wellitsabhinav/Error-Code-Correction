"""Explicit XOR DAGs with depth and observed transition features."""

from collections import Counter
from dataclasses import dataclass
from heapq import heapify, heappop, heappush
from itertools import combinations

from codeforge.shared_graph import synthesize_xor_graph


@dataclass(frozen=True)
class Graph:
    width: int
    gates: tuple
    outputs: tuple

    def analyze(self):
        depth = [0] * self.width
        masks = [1 << i for i in range(self.width)]
        cones = [1 << i for i in range(self.width)]
        fanout = Counter(self.outputs)
        reconvergent = 0
        for ident, (left, right) in enumerate(self.gates, self.width):
            fanout.update((left, right))
            depth.append(1 + max(depth[left], depth[right]))
            masks.append(masks[left] ^ masks[right])
            reconvergent += bool(cones[left] & cones[right])
            cones.append(cones[left] | cones[right] | (1 << ident))
        return masks, depth, fanout, reconvergent

    def metrics(self, samples):
        _, depth, fanout, reconvergent = self.analyze()
        switching = []
        for inputs in samples:
            signatures = list(inputs)
            for left, right in self.gates:
                signatures.append(signatures[left] ^ signatures[right])
            switching.append(sum(signatures[i].bit_count() * (1 + fanout[i])
                                 for i in range(self.width, len(signatures))))
        return {
            "xor_count": len(self.gates), "xor_depth": max(depth),
            "max_fanout": max(fanout.values()), "reconvergent_nodes": reconvergent,
            "shared_xor_nodes": sum(n > 1 for bit, n in fanout.items() if bit >= self.width),
            "weighted_transition_counts": switching,
        }


def build(width, forms, mode, signatures=()):
    terms = [{bit for bit in range(width) if mask >> bit & 1} for mask in forms]
    gates = []
    depths = [0] * width
    transitions = [tuple(batch[i] for batch in signatures) for i in range(width)]

    def append(left, right):
        token = width + len(gates)
        gates.append((left, right))
        depths.append(1 + max(depths[left], depths[right]))
        transitions.append(tuple(a ^ b for a, b in zip(transitions[left], transitions[right])))
        return token

    def activity(left, right):
        return sum((a ^ b).bit_count() for a, b in zip(transitions[left], transitions[right]))

    if mode == "cse":
        names = [f"row-{i:02d}" for i in range(len(forms))]
        shared = synthesize_xor_graph(dict(zip(names, forms)), input_width=width)
        for node in shared["nodes"]:
            assert append(node["left"], node["right"]) == node["node_id"]
        terms = [set(shared["outputs"][name]["tokens"]) for name in names]
    elif mode == "activity":
        while True:
            pairs = Counter(pair for row in terms for pair in combinations(sorted(row), 2)
                            if max(depths[pair[0]], depths[pair[1]]) <= 2)
            repeated = [(pair, count) for pair, count in pairs.items() if count > 1]
            if not repeated:
                break
            (left, right), _ = min(repeated, key=lambda item: (
                activity(*item[0]) / (item[1] - 1), -item[1], max(depths[i] for i in item[0]), item[0]))
            token = append(left, right)
            for row in terms:
                if left in row and right in row:
                    row.difference_update((left, right))
                    row.add(token)
    elif mode != "direct":
        raise ValueError(f"Unknown graph construction {mode}")

    outputs = []
    for row in terms:
        if not row:
            raise ValueError("An empty parity equation violates this generator's matrix contract")
        heap = [(depths[token], token) for token in row]
        heapify(heap)
        while len(heap) > 1:
            depth, left = heappop(heap)
            if mode == "activity":
                # Compare all equally shallow siblings using observed XOR transition counts.
                next_depth = heap[0][0]
                choices = [item for item in heap if item[0] == next_depth]
                choice = min(choices, key=lambda item: (activity(left, item[1]), item[1]))
                heap.remove(choice)
                heapify(heap)
                _, right = choice
            else:
                _, right = heappop(heap)
            new = append(left, right)
            heappush(heap, (depths[new], new))
        outputs.append(heap[0][1])
    graph = Graph(width, tuple(gates), tuple(outputs))
    masks, _, _, _ = graph.analyze()
    if tuple(masks[index] for index in graph.outputs) != tuple(forms):
        raise ValueError("XOR DAG does not implement the requested GF(2) equations")
    return graph
