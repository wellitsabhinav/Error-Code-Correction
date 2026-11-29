"""Audit routed SDF and test exact ns-to-ps normalization under Icarus 13."""

import argparse
from collections import Counter
from decimal import Decimal
import re
import shutil

from common import DEFAULT_RAW, REPO, digest, guest_path, read_json, run_logged, state, worker_lock, write_json, wsl
from power import frozen_dependencies

ARC = re.compile(r"\((INTERCONNECT|IOPATH|SETUP|HOLD|SETUPHOLD|WIDTH|PERIOD|RECOVERY|REMOVAL|RECREM)\b")
TRIPLET = re.compile(r"(?<=\()([-+]?\d+(?:\.\d+)?(?::[-+]?\d*(?:\.\d+)?){0,2})(?=\))")
TIMESCALE = re.compile(r"\(TIMESCALE\s+1\s*(ns|ps)\)")


def scaled_delays(text, source, target, factor):
    matches = TIMESCALE.findall(text)
    if matches != [source]:
        raise ValueError(f"Expected exactly one 1 {source} SDF timescale")
    count = 0
    output = []
    for line in text.splitlines(keepends=True):
        if ARC.search(line):
            def replace(match):
                nonlocal count
                count += 1
                return ":".join(format(Decimal(value) * factor, "f") if value else ""
                                for value in match.group(1).split(":"))
            line = TRIPLET.sub(replace, line)
        line = TIMESCALE.sub(f"(TIMESCALE 1{target})", line)
        output.append(line)
    return "".join(output), count


def normalize(text):
    result, converted = scaled_delays(text, "ns", "ps", 1000)
    previous, reversed_count = scaled_delays(result, "ps", "ns", Decimal("0.001"))

    def canonical(original):
        clean, _ = scaled_delays(original, "ns", "ns", 1)
        # Canonicalize decimal text only in the identified tuple positions.
        def line_tokens(line):
            if not ARC.search(line):
                return line
            return TRIPLET.sub(lambda m: ":".join(
                format(Decimal(v).normalize(), "f") if v else "" for v in m.group(1).split(":")), line)
        return "".join(line_tokens(line) for line in clean.splitlines(keepends=True))

    if not converted or converted != reversed_count or canonical(previous) != canonical(text):
        raise ValueError("SDF transformation did not conserve complete timed equations and endpoints")
    if Counter(ARC.findall(text)) != Counter(ARC.findall(result)):
        raise ValueError("SDF transformation changed timing arc counts")
    return result, converted


def probe(root):
    location = root / "sdf"
    receipt = location / "record.json"
    if receipt.is_file():
        result = read_json(receipt)
        if any(digest(location / name) != key for name, key in result["artifact_sha256"].items()):
            raise ValueError("Conflicting SDF audit artifact")
        return result
    location.mkdir()
    dependencies = frozen_dependencies(root)
    parent = root.parent / "phase2_plus"
    parent_spec = read_json(parent / "campaign.json")["jobs"]["A02"]["attempts"][-1]
    historical = parent / parent_spec["directory"] / "secded_comb/6_final.sdf"
    if digest(historical) != parent_spec["artifact_sha256"]["secded_comb/6_final.sdf"]:
        raise ValueError("Frozen routed SDF failed its receipt check")
    routed = historical.read_text(encoding="ascii")
    model = dependencies["model"].read_text(encoding="ascii")
    transformed, count = normalize(routed)
    normalized = location / "routed-normalized-ps.sdf"
    normalized.write_text(transformed, encoding="ascii", newline="\n")
    real_arcs = Counter(ARC.findall(routed))
    input_fixture = REPO / "research/phase2_plus/simulator/combined.sdf"
    fixture = REPO / "research/phase2_plus/simulator/combined.sv"
    controls = {}
    simulator = guest_path(dependencies["sim"].parents[1])
    for label in ("original-ns", "exact-normalized-ps"):
        trial = location / label
        trial.mkdir()
        source = trial / "combined.sdf"
        if label == "original-ns":
            shutil.copyfile(input_fixture, source)
        else:
            normalized_fixture, _ = normalize(input_fixture.read_text(encoding="ascii"))
            source.write_text(normalized_fixture, encoding="ascii", newline="\n")
        command = wsl("bash", guest_path(fixture.with_name("run_in.sh")), guest_path(trial))
        result = run_logged(command + [simulator + "/bin/iverilog", "-B", simulator + "/lib/ivl", "-g2012",
                                       "-gspecify", "-ginterconnect", "-s", "phase2_combined_tb", "-o",
                                       "test.vvp", guest_path(fixture)], trial / "compile.log", 25)
        run = None
        if result == 0:
            run = run_logged(command + [simulator + "/bin/vvp", "test.vvp", "+SDF=combined.sdf"],
                             trial / "run.log", 25)
        transcript = (trial / "run.log").read_text(encoding="utf-8", errors="replace") if run is not None else ""
        expected = ("FAST 10450 1", "SLOW 11550 1", "FAST 31050 0", "SLOW 32250 0")
        controls[label] = {"compile_exit": result, "simulation_exit": run,
                           "edge_check_pass": run == 0 and all(edge in transcript for edge in expected),
                           "sdf_sha256": digest(source)}
    result = {
        "status": "METHOD_C_UNAVAILABLE",
        "evidence_class": "SDF_SCOPE_AND_SYNTHETIC_AUDIT",
        "routed_source_sha256": digest(historical), "routed_transformed_sha256": digest(normalized),
        "routed_arc_counts": dict(real_arcs), "numeric_tuples_exactly_rescaled": count,
        "functional_library_specify_blocks": len(re.findall(r"^\s*specify\b", model, re.MULTILINE)),
        "transformed_mapping_equivalent": True, "controls": controls,
        "artifact_sha256": {path.relative_to(location).as_posix(): digest(path)
                            for path in location.rglob("*") if path.is_file() and path.suffix != ".vvp"},
    }
    write_json(receipt, result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=type(DEFAULT_RAW), default=DEFAULT_RAW)
    root = p.parse_args().raw.resolve()
    state(root)
    with worker_lock(root, "sdf"):
        print(probe(root))


if __name__ == "__main__":
    main()
