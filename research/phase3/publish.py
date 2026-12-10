"""Publish compact results from verified campaign receipts."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re

from carbon_eval import simulate
from common import CAMPAIGN, CONTRACT, CONTRACT_FILE, DEFAULT_RAW, REPO, digest, read_json, state, write_json
from formal import verify_receipt
from matrix import balanced, hamming
from screen import nondominated
from workload import IDLE, MIX_CASES, OP_CLASSES

OUTPUT = CAMPAIGN / "results"
PARENT = REPO / "research/phase2_plus"
INDEX = ("evidence_class", "eligibility", "artifact_reference", "artifact_sha256")
TABLES = (
    "candidate_registry", "matrix_properties", "formal_qualification", "graph_features",
    "synthesis_results", "physical_results", "energy_results", "idle_power_results", "workload_results",
    "optimization_history", "baseline_comparison", "joint_vs_sequential", "ablation_results",
    "held_out_validation", "lifecycle_carbon", "pareto_frontier",
)


def write_csv(path, rows):
    fields = list(dict.fromkeys((*INDEX, *(name for row in rows for name in row))))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: json.dumps(value, sort_keys=True, separators=(",", ":"))
                             if isinstance(value, (dict, list, tuple)) else value for name, value in row.items()})


def source_info(root, path, evidence, eligibility):
    return {"artifact_reference": path.relative_to(root).as_posix(), "artifact_sha256": digest(path),
            "evidence_class": evidence, "eligibility": eligibility}


def legacy_parent(root):
    receipt = root / "phase2-parent.json"
    preserved = read_json(receipt)
    rows = {}
    path = PARENT / "processed/physical_characterization.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        for raw in csv.DictReader(stream):
            key = raw["architecture_id"]
            identity = f"phase2plus-{key}-seed17-10ns"
            rows[identity] = {
                "candidate_id": key, "physical_identity": identity, "parent_physical_identity": raw["physical_identity"],
                "mode": "route", "group": "Phase II+ reused", "seed": 17, "clock_period_ns": 10.0,
                "latency_cycles": int(raw["latency_cycles"]), "initiation_interval": 1,
                "code_id": hamming(64).code_id, "operation_boundary": "CONCURRENT_CODEC",
                "payload_bits": 64, "codeword_bits": 72,
                "area_um2": float(raw["stdcell_area_um2"]), "die_area_um2": float(raw["die_area_um2"]),
                "setup_wns_ns": float(raw["setup_wns_ns"]), "hold_wns_ns": float(raw["hold_wns_ns"]),
                "hold_pass": True, "setup_pass": True, "route_complete": raw["route_complete"] == "True",
                "setup_violations": int(raw["setup_violations"]), "hold_violations": int(raw["hold_violations"]),
                "detail_route_drc_markers": int(raw["detail_route_drc_markers"]),
                "detail_route_wirelength_um": float(raw["detail_route_wirelength_um"]),
                "routed_artifact_sha256": preserved[key]["artifact_sha256"],
            } | source_info(root, receipt, "REUSED_PHASE2_PLUS_ROUTE", raw["eligibility"])
    return rows


def finish_receipt(root, path, raw):
    spec = raw["spec"]
    qualification = spec["qualification"] or {}
    top = spec["top"]
    name = ("secded_pipe" if "secded_pipe" in top else "secded_comb" if "secded_comb" in top
            else spec["job"])
    is_sram = spec["group"] == "SRAM22_256x72"
    boundary = ("SRAM22_256x72" if is_sram else "EXCLUSIVE_CODEC" if qualification.get("exclusive")
                else "CONCURRENT_CODEC")
    record = {
        "candidate_id": qualification.get("candidate_id", name), "physical_identity": spec["job"],
        "mode": spec["mode"], "group": spec["group"], "seed": spec["seed"],
        "clock_period_ns": spec["clock_period_ns"], "pvt": spec["pvt"], "image": spec["image"],
        "liberty_sha256": spec["liberty_sha256"], "flow_switches": spec["switches"],
        "source_sha256": spec["source_sha256"], "input_sha256": raw["input_fingerprint"],
        "latency_cycles": qualification.get("latency_cycles", 3 if name == "secded_pipe" else 1),
        "initiation_interval": 1, "code_id": qualification.get("code_id", hamming(64).code_id),
        "operation_boundary": boundary, "runtime_seconds": raw["runtime_seconds"],
        "routed_artifact_sha256": {name: key for name, key in raw["artifact_sha256"].items()
                                   if "6_final." in name or "3_3_place_gp.odb" in name},
    }
    for key, value in raw.items():
        if key not in ("spec", "artifact_sha256", "sampled_storage_peak", "input_fingerprint"):
            record[key] = value
    return record | source_info(root, path, raw["evidence_class"], raw["eligibility"])


def logic_depth(netlist, ports):
    """Trace scalar signal connections between mapped cell timing boundaries."""
    text = netlist.read_text(encoding="ascii")
    drivers, aliases = {}, {}
    for alias, source in re.findall(r"\bassign\s+([^;{}]+?)\s*=\s*([^;{}]+?);", text):
        aliases[alias.strip()] = source.strip()
    for cell_type, body in re.findall(r"^\s*(sky130_fd_sc_hd__\w+)\s+\S+\s*\((.*?)\);", text, re.M | re.S):
        if cell_type not in ports:
            continue
        pin_map = dict((pin, value.strip()) for pin, value in re.findall(r"\.(\w+)\(([^()]*)\)", body))
        output_pins = ports[cell_type]
        is_ff = bool(re.search(r"__(?:[es]?df|dl|sdl)", cell_type))
        inputs = tuple(value for pin, value in pin_map.items() if pin not in output_pins)
        for pin in output_pins & pin_map.keys():
            drivers[pin_map[pin]] = (0, ()) if is_ff else (1, inputs)
    values, visiting = {}, set()

    def evaluate(net):
        if net in visiting:
            raise ValueError("Unexpected combinational loop in mapped depth trace")
        if net not in values:
            visiting.add(net)
            if net in drivers:
                cost, paths = drivers[net]
                values[net] = cost + max((evaluate(signal) for signal in paths), default=0)
            else:
                values[net] = evaluate(aliases[net]) if net in aliases else 0
            visiting.remove(net)
        return values[net]

    return max((evaluate(net) for net in drivers), default=None)


def collect_eda(root, receipts):
    suites, qualities, peak = legacy_parent(root), [], []
    model = root.parent / "phase2_plus/B02-ZERO/attempt-1/model/functional.v"
    library = model.read_text(encoding="ascii")
    port_defs = {name: set(re.findall(r"\boutput\s+(\w+);", body)) for name, body in
                 re.findall(r"module\s+(\w+)\s*\([^;]+;(.+?)endmodule", library, re.S)}
    for path in sorted((root / "eda").glob("*/record.json")):
        raw = read_json(path)
        verify_receipt(path.parent, raw)
        receipts.append(path)
        row = finish_receipt(root, path, raw)
        peak.append(raw["sampled_storage_peak"])
        n = raw["spec"]
        counterpart = path.parent / f"logs/sky130hd/{n['top']}/seed{n['seed']}"
        final_report = counterpart / "6_report.json"
        if final_report.is_file():
            final = read_json(final_report)
            for field, metric in {
                "slew_violations": "timing__drv__max_slew",
                "capacitance_violations": "timing__drv__max_cap",
                "macro_count": "design__instance__count__macros",
                "macro_area_um2": "design__instance__area__macros",
            }.items():
                row[field] = final.get(f"finish__{metric}")
        for stage, relative, prefix in (("placed", "3_3_place_gp.json", "globalplace"),
                                        ("cts", "4_1_cts.json", "cts")):
            report = counterpart / relative
            if report.is_file():
                metrics = read_json(report)
                row[f"{stage}_setup_estimate_ns"] = metrics.get(f"{prefix}__timing__setup__ws")
                row[f"{stage}_hold_estimate_ns"] = metrics.get(f"{prefix}__timing__hold__ws")
                row[f"{stage}_area_estimate_um2"] = metrics.get(f"{prefix}__design__instance__area__stdcell")
        if raw["mapped_cell_count"] is not None:
            vc = path.parent / f"results/sky130hd/{n['top']}/seed{n['seed']}/1_2_yosys.v"
            sequential = sum(v for name, v in raw["mapped_cell_types"].items()
                             if re.search(r"__(?:[es]?df|dl|sdl)", name))
            qualities.append({key: row[key] for key in (*INDEX, "candidate_id", "physical_identity", "group",
                "seed", "clock_period_ns", "runtime_seconds", "mapped_area_um2", "mapped_cell_count",
                "mapped_cell_types", "mapped_xor_xnor_count", "zero_wire_setup_hold_ns")} | {
                "evidence_class": "MAPPED_TOOL_SCREEN", "mapped_sequential_count": sequential,
                "mapped_logic_depth": logic_depth(vc, port_defs), "physical_mode": n["mode"],
                "eligibility": "SCREENING_ONLY",
            })
        elif n["mode"] == "synth":
            qualities.append({key: row[key] for key in (*INDEX, "candidate_id", "physical_identity", "group",
                                                        "seed", "clock_period_ns", "runtime_seconds")})
        if n["mode"] == "route":
            suites[row["physical_identity"]] = row
    return suites, qualities, peak


def collect_activity(root, routes, receipts, peak):
    observations, energy, idle, workloads = defaultdict(dict), [], [], []
    for path in sorted((root / "activity").glob("*/*/record.json")):
        raw = read_json(path)
        verify_receipt(path.parent, raw)
        receipts.append(path)
        peak.append(raw["storage"])
        config = raw["config"]
        name, case = config["physical_identity"], config["scenario"]
        route = routes.get(name)
        observed = raw.get("scoreboard") or {}
        observations[name][case] = raw
        classification = "SRAM22_LOGIC_ONLY_ZERO_DELAY" if config.get("macro_capacity_words") else "ZERO_DELAY_ROUTED_ESTIMATE"
        common = source_info(root, path, classification, raw["status"]) | {
            "physical_identity": name, "candidate_id": route["candidate_id"] if route else None,
            "workload": case, "latency_cycles": config["latency_cycles"], "code_id": config["code_id"],
            "clock_period_ns": config["clock_period_ns"], "seed": route["seed"] if route else None,
            "payload_bits": route["payload_bits"] if route else None,
            "codeword_bits": route["codeword_bits"] if route else None,
            "useful_capacity_words": config.get("macro_capacity_words"),
            "window_ps": raw["workload"]["window_ps"], "primary_activity_match": raw["primary_activity_match"],
            "unknown_bit_time_ps": raw["unknown_bit_time_ps"], "workload_sha256": raw["workload"]["logical_workload_sha256"],
            "route_sha256": config["physical_artifact_sha256"], "completed_pairs": observed.get("completed_pairs"),
            "completed_reads": observed.get("completed_reads"), "completed_writes": observed.get("completed_writes"),
            "unit": ("pJ/completed memory-side codec operation" if config["exclusive"] else "pJ/completed pair"),
            "error": raw["error"],
        }
        for method in ("A", "B"):
            item = raw["results"].get(method, {"method": method, "eligibility": raw["status"]})
            energy.append(common | item)
            if item.get("idle_w") is not None:
                unit = ("W of SRAM22 ECC logic groups at quiescent input" if config.get("macro_capacity_words")
                        else "W of clocked codec at quiescent input")
                idle.append(common | item | {"unit": unit})
        workloads.append(common | raw["workload"] | {"exclusive": config["exclusive"],
                         "method_b_energy_pj": raw["results"].get("B", {}).get("energy_pj")})
    return observations, energy, idle, workloads


def transition_residuals(workloads, observations):
    for row in workloads:
        name, case = row["physical_identity"], row["workload"]
        if row["useful_capacity_words"] and case in ("uniform", *CONTRACT["workloads"]["held_out"]):
            cases = observations[name]
            reading = admitted_energy(observations, name, "read_clean")
            writing = admitted_energy(observations, name, "write_clean")
            idle = cases.get(IDLE, {}).get("results", {}).get("B", {}).get("idle_w")
            output = row["method_b_energy_pj"]
            if None not in (reading, writing, idle, output):
                counts = row["operations"]
                simple = (counts.get("read_clean", 0) * reading + counts.get("write_clean", 0) * writing
                          + counts.get(IDLE, 0) * idle * row["period_ps"])
                actual = output * (row["completed_reads"] + row["completed_writes"])
                if actual:
                    row.update({"mixture_estimated_total_pj": simple, "observed_total_pj": actual,
                                "mixture_error_pct": 100 * (simple - actual) / actual})
            continue
        if not row["exclusive"] or case not in (*MIX_CASES, *CONTRACT["workloads"]["held_out"]):
            continue
        cases = observations[name]
        if not set(OP_CLASSES) <= cases.keys() or row["method_b_energy_pj"] is None:
            continue
        per_op = {op: cases[op]["results"].get("B", {}).get("energy_pj") for op in OP_CLASSES if op != IDLE}
        quiescent = cases[IDLE]["results"].get("B", {}).get("idle_w")
        if any(energy is None for energy in per_op.values()) or quiescent is None:
            continue
        idle_per_cycle_pj = quiescent * row["period_ps"]
        counts = row["operations"]
        estimate = sum(counts.get(op, 0) * (energy - 4 * idle_per_cycle_pj /
                       cases[op]["workload"]["stimulus_cycles"]) for op, energy in per_op.items())
        estimate += (counts.get(IDLE, 0) + 4) * idle_per_cycle_pj
        actual = row["method_b_energy_pj"] * (row["completed_writes"] + row["completed_reads"])
        row.update({"mixture_estimated_total_pj": estimate, "observed_total_pj": actual,
                    "mixture_error_pct": 100 * (estimate - actual) / actual,
                    "unlike_operation_transitions": sum(count for transition, count in row["transition_counts"].items()
                                                        if len(set(transition.split(":"))) > 1)})
    by_route = defaultdict(dict)
    for row in workloads:
        if "unlike_operation_transitions" in row:
            by_route[row["physical_identity"]][row["workload"]] = row
    for cases in by_route.values():
        if not set(MIX_CASES) <= cases.keys():
            continue
        a, b = (cases[name] for name in MIX_CASES)
        if a["operations"] != b["operations"]:
            raise ValueError("Transition controls differ in operation counts")
        spread = 100 * (a["observed_total_pj"] - b["observed_total_pj"]) / b["observed_total_pj"]
        delta = a["unlike_operation_transitions"] - b["unlike_operation_transitions"]
        for row in (a, b):
            row["interleaved_minus_blocked_pct"] = spread
        error_limit = CONTRACT["search"]["materiality_percent"]["mixed_residual"]
        if max(abs(a["mixture_error_pct"]), abs(b["mixture_error_pct"])) < error_limit or not delta:
            continue
        change = (a["observed_total_pj"] - b["observed_total_pj"]) / delta
        for row in cases.values():
            adjusted = row["mixture_estimated_total_pj"] + change * row["unlike_operation_transitions"]
            row.update({"fitted_transition_pj_per_unlike_pair": change, "transition_proxy_total_pj": adjusted,
                        "transition_proxy_error_pct": 100 * (adjusted - row["observed_total_pj"]) / row["observed_total_pj"]})


def admitted_energy(activities, identity, case="uniform"):
    row = activities.get(identity, {}).get(case, {})
    method = row.get("results", {}).get("B", {})
    if method.get("eligibility") == "ADMITTED":
        return method.get("energy_pj")
    return None


def compact_pair(routes, activity, reference, candidate, case="uniform", *, allow_legacy_latency=False):
    left = routes.get(reference, {})
    right = routes.get(candidate, {})
    ea = admitted_energy(activity, reference, case)
    eb = admitted_energy(activity, candidate, case)
    same_latency = (left.get("latency_cycles") == right.get("latency_cycles") or allow_legacy_latency)
    comparable = (left.get("eligibility") == right.get("eligibility") == "ADMITTED" and same_latency
                  and left["operation_boundary"] == right["operation_boundary"]
                  and left["clock_period_ns"] == right["clock_period_ns"] and left["seed"] == right["seed"])
    left_trace = activity.get(reference, {}).get(case, {}).get("workload", {}).get("logical_workload_sha256")
    right_trace = activity.get(candidate, {}).get(case, {}).get("workload", {}).get("logical_workload_sha256")
    matching_trace = left_trace is not None and left_trace == right_trace
    return {
        "comparison_reference": reference, "comparison_candidate": candidate, "workload": case,
        "seed": right.get("seed"), "clock_period_ns": right.get("clock_period_ns"),
        "reference_latency_cycles": left.get("latency_cycles"), "candidate_latency_cycles": right.get("latency_cycles"),
        "reference_energy_pj": ea, "candidate_energy_pj": eb,
        "reference_area_um2": left.get("area_um2"), "candidate_area_um2": right.get("area_um2"),
        "energy_improvement_pct": (100 * (ea - eb) / ea if comparable and matching_trace and ea and eb is not None
                                   else None),
        "area_improvement_pct": (100 * (left["area_um2"] - right["area_um2"]) / left["area_um2"]
                                 if comparable else None),
        "matched_logical_workload": matching_trace,
        "latency_condition": "legacy latency comparison" if allow_legacy_latency else "equal latency required",
        "evidence_class": "MATCHED_ROUTED_COMPARISON",
        "eligibility": "ADMITTED" if comparable else "GATES_UNMET_OR_MISSING",
        "artifact_reference": [left.get("artifact_reference"), right.get("artifact_reference")],
        "artifact_sha256": [left.get("artifact_sha256"), right.get("artifact_sha256")],
    }


def snapshot(root):
    receipts = [root / "campaign.json", root / "phase2-parent.json", root / "design/space.json"]
    space = read_json(receipts[-1])
    graph = dict(space["graph_features"])
    registry = dict(space["candidates"])
    controls_path = root / "design/architecture-controls.json"
    controls = read_json(controls_path) if controls_path.is_file() else {}
    retiming_path = root / "design/retiming-plan.json"
    retiming_control = root / "design/retiming-control.json"
    retiming = read_json(retiming_path) if retiming_path.is_file() else {}
    if retiming_control.is_file():
        controls["output_retiming"] = read_json(retiming_control)
    for label, row in controls.items():
        ident = row["candidate_id"]
        graph[ident] = {k: v for k, v in row.items() if k not in ("formal",)}
        registry[ident] = {"candidate_id": ident, "code_id": row["code_id"], "architecture": row["architecture"],
                           "rtl_sha256": row["rtl_sha256"], "matrix_sha256": row["matrix_sha256"], "control": label}
    formal = []
    for path in sorted([*(root / "formal").glob("*/*/record.json"),
                       *(root / "formal-layout").glob("*/record.json"),
                       *root.glob("formal-retiming/record.json")]):
        row = read_json(path)
        verify_receipt(path.parent, row)
        formal.append({**row, **source_info(root, path, row["evidence_class"], row["status"])})
        receipts.append(path)
    for path in sorted((root / "sram22").glob("*/functional.json")):
        row = read_json(path)
        verify_receipt(path.parent, row)
        formal.append({**row, **source_info(root, path, row["evidence_class"], row["status"])})
        receipts.append(path)
    proven = {r.get("candidate_id"): r["status"] for r in formal}
    artifacts = {"candidate_registry": [], "graph_features": [], "matrix_properties": [], "formal_qualification": formal}
    for key, row in registry.items():
        info = source_info(root, receipts[2], "GENERATED_RTL_IDENTITY", proven.get(key, "GRAPH_ONLY"))
        artifacts["candidate_registry"].append(row | info)
    for row in graph.values():
        artifacts["graph_features"].append(row | source_info(root, receipts[2], "GF2_GRAPH_PROXY", "SCREENING_ONLY"))
    for row in space["matrix_properties"].values():
        artifacts["matrix_properties"].append(row | source_info(root, receipts[2], "GF2_MATRIX_RESULT", "VALID"))
    if "width32" in controls:
        width = balanced(32).properties()
        if width["code_id"] != controls["width32"]["code_id"]:
            raise ValueError("The 32-bit control has a conflicting code identity")
        artifacts["matrix_properties"].append(width | source_info(root, controls_path, "GF2_MATRIX_RESULT", "VALID"))
    routes, synth, peak = collect_eda(root, receipts)
    width32 = controls.get("width32", {}).get("candidate_id")
    for row in routes.values():
        row["payload_bits"], row["codeword_bits"] = (32, 39) if row["candidate_id"] == width32 else (64, 72)
    activities, energy, idle, workloads = collect_activity(root, routes, receipts, peak)
    final_storage = root / "validation/final-storage.json"
    if final_storage.is_file():
        receipts.append(final_storage)
        peak.append(read_json(final_storage))
    transition_residuals(workloads, activities)
    sdf = root / "sdf/record.json"
    if sdf.is_file():
        row = read_json(sdf)
        verify_receipt(sdf.parent, row)
        receipts.append(sdf)
        energy.append(source_info(root, sdf, "UNAVAILABLE_DELAY_AWARE", row["status"]) | {"method": "C", "energy_pj": None})
    artifacts.update({"physical_results": list(routes.values()), "synthesis_results": synth, "energy_results": energy,
                      "idle_power_results": idle, "workload_results": workloads})
    plan_path = root / "design/frozen-route-plan.json"
    progress = root / "design/optimization-progress.json"
    history = read_json(progress) if progress.is_file() else []
    plan = read_json(plan_path) if plan_path.is_file() else {"route_choices": {}, "synthesis_orders": {}}
    rplan = plan["route_choices"]
    all_jobs = {key: (f"route-{ident}-seed17-10ns" if ident else None) for key, ident in rplan.items()}
    supplemental_path = root / "design/supplemental-route-plan.json"
    supplemental = read_json(supplemental_path) if supplemental_path.is_file() else {}
    for method, ident in supplemental.get("choices", {}).items():
        identity = f"route-{ident}-seed17-10ns"
        if identity in routes:
            history.append({
                "strategy": method, "phase": "routed", **{f: routes[identity][f] for f in INDEX},
                "candidate_id": ident, "physical_identity": identity,
                "logical_mapped_evaluations": supplemental["per_method_mapped_evaluations"],
                "logical_routed_evaluations": supplemental["per_method_route_evaluations"],
            })
    for key, identity in all_jobs.items():
        if identity in routes:
            history.append({"strategy": key, "phase": "routed", **{f: routes[identity][f] for f in INDEX},
                            "candidate_id": routes[identity]["candidate_id"], "physical_identity": identity,
                            "seed": 17, "clock_period_ns": 10.0})
    artifacts["optimization_history"] = history
    for path in (controls_path, progress, plan_path, supplemental_path, retiming_path, retiming_control,
                 root / "design/supplemental-shortlist.json", root / "validation/legacy-secded-smoke.log",
                 root / "validation/technology.log",
                 root / "design/physical-diagnostic-plan.json", root / "continuation/physical.json",
                 root / "preflight.log"):
        if path.is_file():
            receipts.append(path)

    parent = "phase2plus-secded_comb-seed17-10ns"
    controls_match = {key: all_jobs.get(key) for key in ("B1_B2", "B3", "B4", "B5")}
    controls_match.update({"B0": parent, "legacy-flat": "legacy-a_hsiao_flat",
                           "legacy-hierarchical": "legacy-a_hsiao_hierarchical",
                           "reused-pipeline": "phase2plus-secded_pipe-seed17-10ns"})
    comparison = [compact_pair(routes, activities, parent, target, allow_legacy_latency=label == "reused-pipeline") |
                  {"baseline": label}
                  for label, target in controls_match.items()]
    for seed, period in [(17, 10.0), *((r["seed"], r["clock_period_ns"]) for r in CONTRACT["physical"]["replication"])]:
        common = (("phase2plus-secded_comb-seed17-10ns", "phase2plus-secded_pipe-seed17-10ns") if period == 10 and seed == 17
                  else tuple(f"replication-secded_{kind}-seed{seed}-{period:g}ns" for kind in ("comb", "pipe")))
        comparison.append(compact_pair(routes, activities, *common, allow_legacy_latency=True) |
                          {"baseline": "G01 standalone ranking", "seed": seed, "clock_period_ns": period})
    for ident in sorted(routes):
        if ident.startswith("diagnostic-") and ident.endswith("-secded_comb"):
            alternate = ident.replace("-secded_comb", "-secded_pipe")
            comparison.append(compact_pair(routes, activities, ident, alternate, allow_legacy_latency=True) |
                              {"baseline": "single-factor ranking", "profile": ident.removeprefix("diagnostic-").removesuffix("-secded_comb")})
    if "sram22-same-code-write-isolated-v2-seed17" in routes:
        for case in ("read_clean", "write_clean", "uniform"):
            comparison.append(compact_pair(routes, activities, "sram22-frozen-wrapper-seed17",
                                           "sram22-same-code-write-isolated-v2-seed17", case) |
                              {"baseline": "same-code SRAM22 integration"})
    for label, selector in (("B6 code-first", "S1"), ("B7 random", "random"), ("B10 joint", "J1")):
        comparison.append(compact_pair(routes, activities, parent, all_jobs.get(selector)) | {"baseline": label})
    for name, ident in supplemental.get("choices", {}).items():
        comparison.append(compact_pair(routes, activities, parent, f"route-{ident}-seed17-10ns") | {"baseline": name})
    if retiming:
        comparison.append(compact_pair(routes, activities, f"route-{retiming['reference']}-seed17-10ns",
                                       f"route-{retiming['alternative']}-seed17-10ns") |
                          {"baseline": "same-code output retiming"})
    artifacts["baseline_comparison"] = comparison

    population = {}
    for name, route in routes.items():
        energy_value = admitted_energy(activities, name)
        if (route["eligibility"] == "ADMITTED" and route["seed"] == 17 and route["clock_period_ns"] == 10.0
                and route["latency_cycles"] == 1 and route["operation_boundary"] == "CONCURRENT_CODEC"
                and route["group"] in {"optimization", "Phase II+ reused", "historical-hsiao-controls",
                                       "output-retiming", "supplemental-promotion"}
                and energy_value is not None):
            population[name] = (route["area_um2"], energy_value, -route["setup_wns_ns"])
    frontier = set(nondominated(population))
    artifacts["pareto_frontier"] = [
        {**{key: routes[name][key] for key in (*INDEX, "physical_identity", "candidate_id", "seed", "clock_period_ns",
                                         "area_um2", "setup_wns_ns", "hold_wns_ns")},
         "energy_pj": values[1], "pareto_efficient": name in frontier, "cohort": "100 MHz concurrent latency=1"}
        for name, values in sorted(population.items())]
    routed_union = {name: population[name][1] for name in set(all_jobs.values()) & population.keys()}
    oracle = min(routed_union.values()) if routed_union else None
    best_proxy = min(row["switching_proxy"] for ident, row in graph.items() if ident in space["candidates"]
                     and row["architecture"] == "concurrent")
    strategy_rows = []
    for strategy in CONTRACT["search"]["strategies"]:
        identity = all_jobs.get(strategy)
        route = routes.get(identity, {})
        value = admitted_energy(activities, identity)
        candidate = rplan.get(strategy)
        strategy_rows.append({
            "strategy": strategy, "candidate_id": candidate, "physical_identity": identity,
            "mapped_evaluation_count": len(plan["synthesis_orders"].get(strategy, [])),
            "routed_evaluation_count": int(identity in routes), "routed_energy_pj": value,
            "routed_area_um2": route.get("area_um2"), "setup_wns_ns": route.get("setup_wns_ns"),
            "hold_wns_ns": route.get("hold_wns_ns"), "pareto_coverage_contribution": int(identity in frontier),
            "finite_routed_oracle_pj": oracle,
            "energy_regret_pj": value - oracle if value is not None and oracle is not None else None,
            "graph_proxy_regret": graph[candidate]["switching_proxy"] - best_proxy if candidate else None,
            "eligibility": route.get("eligibility", "UNAVAILABLE"), "evidence_class": "EQUAL_BUDGET_SEARCH_RESULT",
            "artifact_reference": route.get("artifact_reference"), "artifact_sha256": route.get("artifact_sha256"),
        })
    artifacts["joint_vs_sequential"] = strategy_rows
    carbon = simulate(routes, activities)
    artifacts["lifecycle_carbon"] = carbon
    nominal = [row for row in carbon if row["physical_identity"] in population and row["profile"] == "nominal"
               and row["workload"] == "uniform" and row["model"] == "allocated"]
    if len(nominal) >= 2:
        act = min(nominal, key=lambda row: (row["act_area_proxy_lifecycle_kg_co2e"], row["physical_identity"]))
        artifacts["baseline_comparison"].append(compact_pair(routes, activities, parent, act["physical_identity"]) |
                                                {"baseline": "B9 ACT-style nominal selection"})
    density_controls = []
    for method in CONTRACT["search"]["strategies"]:
        key = rplan.get(method)
        trial = next((job for job, row in routes.items() if row["group"] == "equal-budget-floorplan"
                     and row["candidate_id"] == key), None)
        if trial:
            density_controls.append(compact_pair(routes, activities, all_jobs[method], trial) |
                                    {"baseline": "equal-budget utilization treatment", "strategy": method})
    artifacts["baseline_comparison"].extend(density_controls)
    held = root / "design/held-out-plan.json"
    holdout = read_json(held) if held.is_file() else {}
    if held.is_file():
        receipts.append(held)
    held_rows = []
    if holdout:
        lhs, rhs = holdout["comparator"], holdout["selected"]
        for seed in (17, *holdout["seeds"]):
            left = f"route-{lhs}-seed{seed}-10ns"
            right = f"route-{rhs}-seed{seed}-10ns"
            for case in ("uniform", *holdout["workloads"]):
                if seed == 17 and case == "uniform":
                    continue
                held_rows.append(compact_pair(routes, activities, left, right, case) | {
                    "study": "initial optimization", "seed": seed,
                    "left_placement_sha256": routes.get(left, {}).get("global_placement_semantic_sha256"),
                    "right_placement_sha256": routes.get(right, {}).get("global_placement_semantic_sha256"),
                })
    if retiming:
        lhs, rhs = retiming["reference"], retiming["alternative"]
        for seed in retiming["held_out_seeds"]:
            left, right = (f"route-{i}-seed{seed}-10ns" for i in (lhs, rhs))
            for case in ("uniform", *retiming["held_out_workloads"]):
                held_rows.append(compact_pair(routes, activities, left, right, case) | {
                    "study": "same-code output retiming", "seed": seed,
                    "left_placement_sha256": routes.get(left, {}).get("global_placement_semantic_sha256"),
                    "right_placement_sha256": routes.get(right, {}).get("global_placement_semantic_sha256"),
                })
    if "width32" in controls:
        record = controls["width32"]["formal"]
        held_rows.append({
            "evidence_class": record["evidence_class"], "eligibility": record["status"],
            "candidate_id": record["candidate_id"], "width": 32, "artifact_reference": record["artifact_reference"],
            "artifact_sha256": digest(root / record["artifact_reference"]),
        })
    artifacts["held_out_validation"] = held_rows
    ctrl_ids = {name: f"route-{row['candidate_id']}-seed17-10ns" for name, row in controls.items()}
    ablations = [
        ("matrix_row_balance", all_jobs.get("B1_B2"), all_jobs.get("B3"), "uniform"),
        ("workload_matrix_assignment", all_jobs.get("B3"), all_jobs.get("B4"), "uniform"),
        ("greedy_xor_sharing", all_jobs.get("B3"), all_jobs.get("B5"), "uniform"),
        ("code_first_vs_joint_strategy", all_jobs.get("S1"), all_jobs.get("J1"), "uniform"),
        ("operand_isolation", ctrl_ids.get("D0_exclusive"), ctrl_ids.get("D1_isolated"), "mix_interleaved"),
        ("encoder_decoder_sharing", ctrl_ids.get("D1_isolated"), ctrl_ids.get("E_shared"), "mix_interleaved"),
        ("pipeline_cut", ctrl_ids.get("F_input_cuts"), ctrl_ids.get("F_syndrome_cuts"), "uniform"),
    ]
    if retiming:
        ablations.append(("output_register_retiming", f"route-{retiming['reference']}-seed17-10ns",
                          f"route-{retiming['alternative']}-seed17-10ns", "uniform"))
    artifacts["ablation_results"] = [compact_pair(routes, activities, left, right, case) | {"ablation": name}
                                    for name, left, right, case in ablations]
    if rplan.get("J1"):
        matched_without_adaptive = rplan["J1"] in plan["synthesis_orders"]["J1"][:3]
        artifacts["ablation_results"].append({
            "ablation": "mapped_feedback_proposals", "candidate_id": rplan["J1"],
            "promoted_candidate_in_first_three_pre_feedback": matched_without_adaptive,
            "evidence_class": "FROZEN_SEARCH_PATH", "eligibility": "TRACE_OBSERVATION",
            "artifact_reference": plan_path.relative_to(root).as_posix(), "artifact_sha256": digest(plan_path),
        })
    if len(supplemental.get("choices", {})) == 2:
        lhs, rhs = ("route-" + candidate + "-seed17-10ns" for candidate in supplemental["choices"].values())
        artifacts["ablation_results"].append(compact_pair(routes, activities, lhs, rhs) |
                                            {"ablation": "nominal_carbon_promotion_objective"})
    info = decision(routes, activities, all_jobs, strategy_rows, population, carbon, held_rows, holdout, peak)
    info["new_physical_jobs"] = sum(row["evidence_class"] == "ROUTED_TOOL_RESULT" for row in routes.values())
    info["new_physical_admitted"] = sum(row["evidence_class"] == "ROUTED_TOOL_RESULT"
                                        and row["eligibility"] == "ADMITTED" for row in routes.values())
    info["new_physical_runtime_seconds"] = sum(row.get("runtime_seconds", 0) for row in routes.values())
    info["standalone_synthesis_jobs"] = sum(row.get("physical_mode") == "synth" for row in synth)
    info["standalone_synthesis_runtime_seconds"] = sum(row.get("runtime_seconds", 0) for row in synth
                                                       if row.get("physical_mode") == "synth")
    info["admitted_zero_delay_workloads"] = sum(row.get("method") == "B" and row["eligibility"] == "ADMITTED"
                                                for row in energy)
    info["initial_optimization_mapped_unique"] = plan.get("mapped_unique")
    info["initial_optimization_routed_unique"] = len(set(all_jobs.values()) & routes.keys())
    continuation = root / "continuation/physical.json"
    if continuation.is_file():
        info["stages"] = read_json(continuation)
    return artifacts, info, sorted(set(receipts))


def decision(routes, activity, jobs, strategies, population, carbon, hold_rows, plan, peak):
    limits = CONTRACT["search"]["materiality_percent"]
    joint = next(row for row in strategies if row["strategy"] == "J1")
    sequential = [row for row in strategies if row["strategy"] != "J1" and row["routed_energy_pj"] is not None]
    comparable = [row for row in sequential if row["mapped_evaluation_count"] == joint["mapped_evaluation_count"]]
    top_seq = min(comparable, key=lambda r: r["routed_energy_pj"]) if comparable else None
    result = None
    if joint["routed_energy_pj"] is not None and top_seq is not None:
        result = 100 * (top_seq["routed_energy_pj"] - joint["routed_energy_pj"]) / top_seq["routed_energy_pj"]
    controls = {jobs.get(name) for name in ("B1_B2", "B3", "B4", "B5")} | {
        "phase2plus-secded_comb-seed17-10ns", "legacy-a_hsiao_flat", "legacy-a_hsiao_hierarchical"
    }
    baseline = {name: population[name] for name in controls & population.keys()}
    novel = {name: values for name, values in population.items() if name not in controls}
    strongest = {thing: min(baseline, key=lambda name: (baseline[name][axis], name)) for axis, thing in
                 [(0, "area"), (1, "energy")]} if baseline else {}
    best_novel = {thing: min(novel, key=lambda name: (novel[name][axis], name)) for axis, thing in
                  [(0, "area"), (1, "energy")]} if novel else {}
    effects = {}
    for axis, metric in enumerate(("area", "energy")):
        if strongest and best_novel:
            first, last = population[strongest[metric]][axis], population[best_novel[metric]][axis]
            effects[metric] = 100 * (first - last) / first
    carbon_choices = []
    cases = defaultdict(list)
    for row in carbon:
        if row["physical_identity"] in population and row["workload"] == "uniform":
            cases[row["profile"], row["model"]].append(row)
    for (profile, model), options in sorted(cases.items()):
        lowest_energy = min(options, key=lambda row: (row["energy_pj"], row["physical_identity"]))
        lowest_carbon = min(options, key=lambda row: (row["lifecycle_kg_co2e"], row["physical_identity"]))
        lowest_act = min(options, key=lambda row: (row["act_area_proxy_lifecycle_kg_co2e"], row["physical_identity"]))
        if len(options) < 2:
            continue
        carbon_choices.append({
            "profile": profile, "model": model, "options": len(options),
            "energy_choice": lowest_energy["physical_identity"], "carbon_choice": lowest_carbon["physical_identity"],
            "act_choice": lowest_act["physical_identity"],
            "exact_oracle_regret_energy_policy_kg_co2e": (
                lowest_energy["lifecycle_kg_co2e"] - lowest_carbon["lifecycle_kg_co2e"]),
            "exact_oracle_regret_act_policy_kg_co2e": (
                lowest_act["lifecycle_kg_co2e"] - lowest_carbon["lifecycle_kg_co2e"]),
            "scoped_carbon_improvement_pct": 100 * (lowest_energy["lifecycle_kg_co2e"] -
                lowest_carbon["lifecycle_kg_co2e"]) / lowest_energy["lifecycle_kg_co2e"],
        })
    optim_validation = [row for row in hold_rows if row.get("study") == "initial optimization"]
    seed_results = [row for row in optim_validation if row.get("workload") == "uniform" and row["seed"] in (13, 23)]
    seed_pass = (len(seed_results) == 2 and all(row["energy_improvement_pct"] is not None and
                 row["energy_improvement_pct"] >= limits["energy"] for row in seed_results) and all(
                     len({row.get(field) for row in seed_results} - {None}) == 2 for field in
                     ("left_placement_sha256", "right_placement_sha256")))
    independent_workloads = [row for row in optim_validation if row.get("workload") in CONTRACT["workloads"]["held_out"]]
    workload_pass = (len(independent_workloads) == 9 and all(row["energy_improvement_pct"] is not None and
                     row["energy_improvement_pct"] >= limits["energy"] for row in independent_workloads))
    go1 = any(value >= limits[name] for name, value in effects.items())
    go2 = result is not None and result >= limits["energy"]
    go3 = any(r["scoped_carbon_improvement_pct"] >= limits["lifecycle"] and r["options"] >= 2 for r in carbon_choices)
    retimed = [row for row in hold_rows if row.get("study") == "same-code output retiming"]
    retimed_pass = (len(retimed) == 8 and all(row["energy_improvement_pct"] is not None
                       and row["energy_improvement_pct"] >= limits["energy"]
                       and row["area_improvement_pct"] >= limits["area"] for row in retimed)
                    and all(len({row.get(field) for row in retimed} - {None}) == 2 for field in
                            ("left_placement_sha256", "right_placement_sha256")))
    return {
        "evidence_class": "CAMPAIGN_RESEARCH_DECISION", "campaign_id": CONTRACT["campaign_id"],
        "GO-1_hardware": "PASS" if go1 else "NOT_ESTABLISHED" if not effects else "NO_MATERIAL_IMPROVEMENT",
        "GO-2_joint_strategy": "PASS" if go2 else "NOT_ESTABLISHED" if result is None else "NO_MATERIAL_IMPROVEMENT",
        "GO-3_lifecycle_selection": "CONDITIONAL_PASS" if go3 else "NO_MATERIAL_CHANGE" if carbon_choices else "UNAVAILABLE",
        "GO-4_independent": ("PASS_RETIMING" if retimed_pass else "PASS_INITIAL_OPTIMIZATION" if seed_pass and workload_pass
                             else "NOT_ESTABLISHED" if not plan else "NOT_ALL_PASS"),
        "hardware_decision": ("GO_IN_DECLARED_SCOPE" if go1 and (retimed_pass or seed_pass and workload_pass) else
                              "CONDITIONAL" if go1 else "NO_MATERIAL_IMPROVEMENT" if effects else "EVIDENCE_PENDING"),
        "publication_decision": ("CONDITIONAL" if go2 else "NO_GO_FOR_JOINT_NOVELTY"
                                 if result is not None else "EVIDENCE_PENDING"),
        "threshold_percent": limits, "best_new_vs_strongest_control_percent": effects,
        "best_optimized_physical_identity": best_novel, "strongest_control_physical_identity": strongest,
        "joint_vs_best_equal_budget_direct_energy_pct": result,
        "best_sequential_or_random": top_seq["strategy"] if top_seq else None,
        "carbon_choices": carbon_choices, "holdout_pair": {key: plan.get(key) for key in ("selected", "comparator")},
        "held_out_placement_material_energy_pass": seed_pass, "held_out_workloads_material_energy_pass": workload_pass,
        "retimed_heldout_energy_and_area_pass": retimed_pass,
        "peak_sampled_retained_storage": max(peak, key=lambda row: row["retained_bytes"], default=None),
        "artifacts": [name + ".csv" for name in TABLES],
    }


def publish(root, out):
    tables, result, receipts = snapshot(root)
    out.mkdir(parents=True, exist_ok=True)
    identities = {path.relative_to(root).as_posix(): digest(path) for path in receipts}
    for table in TABLES:
        for row in tables[table]:
            if isinstance(row.get("artifact_reference"), str) and not row.get("artifact_sha256"):
                row["artifact_sha256"] = identities.get(row["artifact_reference"])
        write_csv(out / (table + ".csv"), tables[table])
    write_json(out / "research_decision.json", result)
    manifest = {
        "campaign": state(root), "contract_sha256": digest(CONTRACT_FILE),
        "source_model": "research/phase2_plus/sustainability",
        "raw_receipts": identities,
        "published_sha256": {name: digest(out / name) for name in
                             [*(table + ".csv" for table in TABLES), "research_decision.json"]},
    }
    write_json(out / "manifest.json", manifest)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    p.add_argument("--output", type=Path, default=OUTPUT)
    options = p.parse_args()
    info = publish(options.raw.resolve(), options.output.resolve())
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
