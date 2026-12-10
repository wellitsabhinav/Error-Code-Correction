#!/usr/bin/env python3
"""Derive matched layout, fault-service, and carbon evidence from this campaign's receipts."""

import argparse
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from itertools import combinations, product
import math
from pathlib import Path
import re
import sys

from activity import CONTROLS as REPLAY_CONTROLS, OPERATIONS, VIEWS, verify_window
from layout import CAMPAIGN, CANDIDATES, CONTRACT, CONTROLS, FINALS, FLOW, HDL, PLATFORMS, ROOT, digest
from layout import log_root, read_json, result_root, write_json
from pair_physics import COUPLING_FF, PARTITIONS, STRESS_MULTIPLIER, bracket_response, derive as derive_devices
from prove_boundary import cutpoints, miter
from prove_polar_detection import miter as polar_flag_miter
from qualify_logic import PASS, evaluate, inject
from reference import FILL_PATTERNS, TEST, encode, injection_vectors, line, prove_codes, workload_vectors
from timing_sweep import ARTIFACTS as TIMING_ARTIFACTS, CONTROLS as TIMING_CONTROLS, PERIODS_NS, clock_constraint, timings

sys.path.append(str(CAMPAIGN.with_name("open_node_ecc_leakage_r1")))
sys.path.append(str(CAMPAIGN.with_name("open_node_ecc_workload_ppas_r1")))
from analyze_study import grid_factors, timing_pass
from reproduce import report, value
from research.phase2_plus.lifecycle import deployment, pareto_front


POWER = ("internal", "switching", "leakage", "total")
UNAVAILABLE = {"silicon_fmax_hz": None, "whole_memory_energy_j": None, "foundry_signoff_pass": None,
               "field_upset_rate": None, "manufacturing_kgco2e": None, "full_lifecycle_kgco2e": None}


def check_hash(path, expected):
    if digest(path) != expected:
        raise ValueError(f"Artifact identity differs at {path}")


def optional_json(path):
    return read_json(path) if path.is_file() else {}


def optional_text(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def fill_geometry(path):
    if not path.is_file():
        return None
    text = path.read_text(encoding="ascii")
    unit = re.search(r"(?m)^UNITS DISTANCE MICRONS (\d+)\s*;", text)
    if unit is None:
        raise ValueError(f"Missing DEF units in {path}")
    section = re.search(r"(?ms)^FILLS\s+(\d+)\s*;\s*(.*?)^END FILLS\s*$", text)
    if section is None:
        return {"shapes": 0, "rectangles_by_layer": {}, "rectangle_area_um2_by_layer": {}}
    sections = re.findall(r"(?ms)^\s*-\s+LAYER\s+(\S+)\s+([^;]*);", section[2])
    counts, area = Counter(), Counter()
    for layer, shape in sections:
        rectangles = re.findall(r"RECT\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)", shape)
        counts[layer] += len(rectangles)
        for x0, y0, x1, y1 in rectangles:
            area[layer] += abs(int(x1) - int(x0)) * abs(int(y1) - int(y0))
    return {"shapes": int(section[1]), "rectangles_by_layer": dict(counts),
            "rectangle_area_um2_by_layer": {layer: count / int(unit[1]) ** 2 for layer, count in area.items()}}


def signal_geometry(path):
    text = path.read_bytes()
    sections = re.findall(rb"(?ms)^(COMPONENTS|PINS|NETS)\s+\d+\s*;\s*(.*?)^END \1\s*$", text)
    if {section for section, _ in sections} != {b"COMPONENTS", b"PINS", b"NETS"}:
        raise ValueError(f"Missing DEF signal geometry at {path}")
    return sha256(b"\x00".join(b" ".join(content.split()) for _, content in sections)).hexdigest()


def spef_content(path):
    with path.open("rb") as stream:
        value = sha256()
        for line_ in stream:
            if not line_.startswith(b"*DATE"):
                value.update(line_)
        return value.hexdigest()


def net_capacitances(path):
    unit = None
    names, capacitances = {}, {}
    spelling = re.compile(r"^(\*\d+)\s+(\S+)")
    with path.open(encoding="ascii") as stream:
        for line_ in stream:
            if line_.startswith("*C_UNIT "):
                _, scale, label = line_.split()
                unit = Decimal(scale) * {"FF": 1, "PF": 1000}[label]
            elif line_.startswith("*D_NET "):
                _, key, total = line_.split()[:3]
                name = names.get(key, key)
                if unit is None or name in capacitances:
                    raise ValueError(f"Ambiguous SPEF capacitance data in {path}")
                capacitances[name] = Decimal(total) * unit
            elif (match := spelling.match(line_)) and match[1] not in names:
                names[match[1]] = match[2]
    if not capacitances:
        raise ValueError(f"Missing signal-net capacitances in {path}")
    return capacitances


def matched_fill(raw, layouts):
    results = []
    index = {(row["platform"], row["candidate"], row["view"]): row for row in layouts}
    for platform, candidate, view in index:
        if view != "filled":
            continue
        base, filled = (index[(platform, candidate, flag)] for flag in VIEWS)
        row = {"platform": platform, "candidate": candidate, "status": filled["status"],
               "common_route_checkpoint": filled["shared_checkpoint"], "same_signal_def": filled["same_signal_def"],
               "capacitance_delta": None, "operation_energy_delta_j": None}
        if filled["status"] == "FINISHED" and base["status"] == "FINISHED":
            case = raw / "layouts" / platform / candidate
            top = CANDIDATES[candidate]["top"]
            b_cap, f_cap = (net_capacitances(result_root(case, flag, platform, top) / "6_final.spef") for flag in VIEWS)
            common = b_cap.keys() & f_cap.keys()
            deltas = [f_cap[name] - b_cap[name] for name in common]
            row["capacitance_delta"] = {"matched_signal_nets": len(common), "changed_total_capacitance_nets": sum(bool(x) for x in deltas),
                                        "only_unfilled_nets": len(b_cap.keys() - f_cap.keys()),
                                        "only_filled_nets": len(f_cap.keys() - b_cap.keys()),
                                        "sum_delta_ff": float(sum(deltas)) if common else None,
                                        "max_absolute_delta_ff": float(max(map(abs, deltas))) if common else None}
            if base["decision_eligible"] and filled["decision_eligible"]:
                row["operation_energy_delta_j"] = {
                    op: filled["windows"][op]["operation_energy_j"]["total"] - base["windows"][op]["operation_energy_j"]["total"]
                    for op in OPERATIONS if not op.startswith("idle_")}
        results.append(row)
    return results


def timing_controls(raw, layouts):
    source = raw / "timing_sensitivity"
    run = optional_json(source / "run.json")
    if not run:
        return None
    for name in TIMING_CONTROLS:
        check_hash(CAMPAIGN / name, run["source_sha256"][name])
    records = []
    for row in layouts:
        platform, name, view = (row[key] for key in ("platform", "candidate", "view"))
        for label, corner in timings(platform):
            trial = source / platform / name / view / label
            receipt = optional_json(trial / "receipt.json")
            if not receipt:
                continue
            case = raw / "layouts" / platform / name
            sdc_parent = result_root(case, view, platform, CANDIDATES[name]["top"])
            for option in TIMING_ARTIFACTS:
                check_hash(sdc_parent / option, receipt["input_sha256"][option])
            for script in TIMING_CONTROLS:
                check_hash(trial / script, run["source_sha256"][script])
            if receipt["libraries"] != corner["libraries"] or receipt["periods_ns"] != list(PERIODS_NS):
                raise ValueError(f"Clock or corner inputs differ in {trial}")
            for period in PERIODS_NS:
                sdc = trial / f"clock_{period}.sdc"
                check_hash(sdc, receipt["sdc_sha256"][str(period)])
                if sdc.read_bytes() != clock_constraint(sdc_parent / "6_final.sdc", platform, period):
                    raise ValueError(f"Unexpected constraint difference in {sdc}")
                code = optional_text(trial / f"clock_{period}.exit")
                exit_code = int(code) if code else None
                log = optional_text(trial / f"clock_{period}.log")
                metrics = None
                if exit_code == 0 and log.strip().endswith("FAMILY_TIMING_COMPLETE"):
                    units = PLATFORMS[platform]["time_unit"]
                    if not re.search(rf"(?m)^\s*time\s+1{units}\s*$", log):
                        raise ValueError(f"Unexpected timing units in {trial}")
                    batch = optional_text(trial / "batch.log")
                    if any(f"platforms/{platform}/{library}: OK" not in batch for library in corner["libraries"]):
                        raise ValueError(f"Liberty checksums were not verified in {trial}")
                    scale = 1e-3 if units == "ps" else 1
                    fields = {"setup_wns_ns": "worst slack max", "hold_wns_ns": "worst slack min",
                              "setup_tns_ns": "tns max", "hold_tns_ns": "tns min"}
                    metrics = {field: number * scale if (number := value(log, metric)) is not None else None
                               for field, metric in fields.items()}
                    metrics.update(setup_violations=value(log, "NODE_SETUP_VIOLATIONS", int),
                                   hold_violations=value(log, "NODE_HOLD_VIOLATIONS", int))
                records.append({"platform": platform, "candidate": name, "view": view, "corner": label,
                                "voltage_v": corner["voltage_v"], "temperature_c": corner["temperature_c"],
                                "timing_target_ns": period, "exit": exit_code, "timing": metrics,
                                "setup_pass": timing_pass(metrics, "setup"), "hold_pass": timing_pass(metrics, "hold")})
    return {"periods_ns": PERIODS_NS, "fixed_routed_parasitics": True, "records": records}


def replay_windows(raw, case, row, view, route_pass):
    platform, candidate, top = (row[k] for k in ("platform", "candidate", "top"))
    final = result_root(case, view, platform, top)
    stage = raw / "activity" / platform / candidate / view
    receipt = optional_json(stage / "receipt.json")
    if receipt.get("compile_exit") == 0:
        check_hash(final / "6_final.v", receipt["netlist_sha256"])
        models = raw / "cell_models" / platform
        receipt_models = read_json(models / "receipt.json")
        if receipt_models["libraries"] != PLATFORMS[platform]["libraries"] or receipt_models["exit"] != 0:
            raise ValueError(f"Unverified Liberty model generation for {platform}")
        check_hash(models / "cell_models.v", receipt_models["sha256"])
        if receipt_models["sha256"] != receipt["cell_models_sha256"]:
            raise ValueError(f"Cell model provenance differs at {stage}")
    batch = optional_text(stage / "batch.log")
    windows = {}
    for op in OPERATIONS:
        window = stage / op
        registered = receipt.get("windows", {}).get(op)
        exit_text = optional_text(window / "openroad.exit")
        tool_exit = int(exit_text) if exit_text else None
        simulation = None
        if registered:
            vectors = list(workload_vectors(candidate, op))
            expected = "".join(vectors[-TEST["warmup_cycles"]:] + vectors).encode("ascii")
            actual = window / "vectors.txt"
            check_hash(actual, registered["vectors_sha256"])
            if actual.read_bytes() != expected:
                raise ValueError(f"Workload differs at {actual}")
            simulation = verify_window(window, op, registered["simulation_exit"])
            if simulation != registered["observation"]:
                raise ValueError(f"Activity receipt differs in {window}")
        power = None
        rails = None
        ir_drop = None
        coverage = None
        if tool_exit is not None:
            log = optional_text(window / "openroad.log")
            if platform == "gf180":
                rails = {rail: f"FAMILY_RAIL_COMPLETE {rail}" in log.splitlines() for rail in ("VDD", "VSS")}
                ir_drop = dict.fromkeys(rails)
                segments = re.split(r"(?m)^FAMILY_RAIL_COMPLETE (VDD|VSS)\s*$", log)
                for block, rail in zip(segments[:-1:2], segments[1::2], strict=True):
                    ir_drop[rail] = value(block, "Worstcase IR drop:")
            if tool_exit == 0:
                tech = PLATFORMS[platform]
                if any(f"platforms/{platform}/{name}: OK" not in batch for name in tech["libraries"]):
                    raise ValueError(f"Liberty hashes were not verified at {stage}")
                power = report(log, tech["time_unit"])
                if power:
                    ann, omitted = power["annotated_pins"], power["unannotated_pins"]
                    coverage = ann / (ann + omitted) if None not in (ann, omitted) and ann + omitted else None
        setup, hold = timing_pass(power, "setup"), timing_pass(power, "hold")
        qualified = (route_pass is True and setup is True and hold is True and simulation is not None
                     and coverage is not None and coverage >= TEST["min_pin_coverage"]
                     and (rails is None or all(rails.values())))
        energy = None
        if qualified and simulation["completed"]:
            scale = simulation["window_ns"] * 1e-9 / simulation["completed"]
            energy = {part: power[f"{part}_w"] * scale for part in POWER}
        windows[op] = {"simulation": simulation, "replay_exit": tool_exit, "pin_coverage": coverage,
                       "setup_pass": setup, "hold_pass": hold, "gf180_rails_complete": rails,
                       "gf180_worstcase_static_ir_drop_v": ir_drop,
                       "qualified": qualified, "power": power, "operation_energy_j": energy}
    return windows, receipt.get("compile_exit")


def normalize_case(raw, platform, candidate, source_hashes):
    top = CANDIDATES[candidate]["top"]
    case = raw / "layouts" / platform / candidate
    row = optional_json(case / "case.json")
    recipe = FLOW["fill_sha256"].get(platform)
    if row:
        if (row["platform"], row["candidate"], row["top"]) != (platform, candidate, top):
            raise ValueError(f"Layout receipt identifies a different implementation in {case}")
        check_hash(case / "config.mk", row["config_sha256"])
        for view in VIEWS:
            for path, sha in row["layout_views"][view]["sha256"].items():
                check_hash(case / path, sha)
            status_file = case / f"{view}.exit"
            if status_file.is_file() and int(status_file.read_text()) != row["layout_views"][view]["exit"]:
                raise ValueError(f"Layout exit differs in {status_file}")
    roots = {view: result_root(case, view, platform, top) for view in VIEWS}
    paired_checkpoint = None
    if all((root / filename).is_file() for root in roots.values() for filename in ("5_route.odb", "5_route.sdc")):
        paired_checkpoint = all(digest(roots["unfilled"] / filename) == digest(roots["filled"] / filename)
                                for filename in ("5_route.odb", "5_route.sdc"))
        if not paired_checkpoint:
            raise ValueError(f"The density-fill branches have different route parents in {case}")
    unfilled_route = optional_json(log_root(case, "unfilled", platform, top) / "5_2_route.json") if row else {}
    identities = {}
    for view, result in roots.items():
        records = row.get("layout_views", {}).get(view, {})
        log = optional_text(case / f"{view}.log") if records else ""
        finish = optional_json(log_root(case, view, platform, top) / "6_report.json") if records else {}
        hashes = records.get("sha256", {})
        geometry = fill_geometry(result / "6_final.def") if (result / "6_final.def").relative_to(case).as_posix() in hashes else None
        have_finish = all((result / name).relative_to(case).as_posix() in hashes for name in FINALS)
        same_signal = None
        resolved_parasitic_change = None
        if view == "filled" and paired_checkpoint and geometry and (roots["unfilled"] / "6_final.def").is_file():
            same_signal = signal_geometry(result / "6_final.def") == signal_geometry(roots["unfilled"] / "6_final.def")
            if have_finish and (roots["unfilled"] / "6_final.spef").is_file():
                resolved_parasitic_change = spef_content(result / "6_final.spef") != spef_content(roots["unfilled"] / "6_final.spef")
        route = unfilled_route if view == "unfilled" or paired_checkpoint and same_signal else {}
        markers = route.get("detailedroute__route__drc_errors")
        flow_ok = records.get("exit") == 0 and have_finish
        if view == "filled" and not recipe:
            status = "NO_PINNED_FILL_RECIPE"
        elif flow_ok:
            status = "FINISHED" if view == "unfilled" or (geometry and geometry["shapes"] > 0 and same_signal) else "FILL_UNQUALIFIED"
        elif records.get("exit") is not None:
            status = "FLOW_FAILED"
        elif row.get("tool_exit") == 124:
            status = "TIME_LIMIT"
        else:
            status = "NO_FINISHED_FLOW_RECEIPT"
        route_pass = markers == 0 if markers is not None else None
        windows, compile_exit = replay_windows(raw, case, row, view, route_pass) if row else ({}, None)
        grid_failed = "PSM-0021" in log or "PSM-0038" in log
        eligible = status == "FINISHED" and route_pass is True and not grid_failed and all(
            windows.get(op, {}).get("qualified", False) for op in OPERATIONS)
        primary = next((window["power"] for window in windows.values() if window["power"] is not None), {})
        identities[view] = {"platform": platform, "candidate": candidate, "view": view, "status": status,
                            "corner": PLATFORMS[platform]["corner"], "voltage_v": PLATFORMS[platform]["voltage_v"],
                            "temperature_c": PLATFORMS[platform]["temperature_c"], "clock_period_ns": FLOW["period_ns"],
                            "seed": FLOW["seed"], "source_sha256": {name: source_hashes[name] for name in HDL[candidate]},
                            "container_exit": row.get("tool_exit"), "layout_exit": records.get("exit"),
                            "extracted_artifacts_present": have_finish, "detailed_route_markers": markers,
                            "signal_route_pass": route_pass, "setup_pass": timing_pass(primary or None, "setup"),
                            "hold_pass": timing_pass(primary or None, "hold"), "setup_wns_ns": primary.get("setup_wns_ns"),
                            "hold_wns_ns": primary.get("hold_wns_ns"), "grid_solver_failed": grid_failed,
                            "stdcell_area_um2": finish.get("finish__design__instance__area__stdcell", primary.get("stdcell_area_um2")),
                            "wirelength_um": route.get("detailedroute__route__wirelength"),
                            "vias": route.get("detailedroute__route__vias"), "filled_def": geometry, "sim_compile_exit": compile_exit,
                            "fill_recipe_sha256": recipe if view == "filled" else None,
                            "shared_checkpoint": paired_checkpoint if view == "filled" else None,
                            "same_signal_def": same_signal, "spef_diff_excluding_date": resolved_parasitic_change,
                            "decision_eligible": eligible, "windows": windows,
                            "errors": [item.strip() for item in log.splitlines()
                                       if "[ERROR" in item or item.startswith("ERROR:")], **UNAVAILABLE}
    return identities


def logic_records(raw):
    proof = raw / "logic_proof_final"
    harness = raw / "logic_proof_boundary"
    model = prove_codes()
    if read_json(proof / "model_proof.json") != model:
        raise ValueError("Parity-check or distance proof disagrees with the archived proof")
    for name in ("qualify_logic.py", "reference.py", "verify_codecs.py"):
        check_hash(proof / name, digest(CAMPAIGN / name))
    if harness.is_dir():
        check_hash(harness / "prove_boundary.py", digest(CAMPAIGN / "prove_boundary.py"))
    records = {}
    for candidate in CANDIDATES:
        source = proof / candidate
        summary = read_json(source / "summary.json")
        vectors = source / "injection_vectors.txt"
        if vectors.read_bytes() != "".join(injection_vectors(candidate)).encode("ascii"):
            raise ValueError(f"Stored-fill injection vectors differ in {source}")
        graph = source / "decoder.json"
        measured = evaluate(graph, candidate, vectors)
        if any(value != summary[key] for key, value in measured.items()):
            raise ValueError(f"Elaborated RTL proof replay differs in {source}")
        for port, item in summary["linear"].items():
            if item.get("graph_sha256"):
                check_hash(source / f"linear_{port}.json", item["graph_sha256"])
        bus = summary["four_cycle_bus"]
        log = source / "temporal.log"
        check_hash(log, bus["log_sha256"])
        if (bus["status"] == "PASS") != (bus["tool_exit"] == 0 and PASS in optional_text(log)):
            raise ValueError(f"SAT pass marker differs in {source}")
        cut = optional_json(harness / candidate / "receipt.json")
        if cut.get("wrapper_exit") == 0:
            interface = harness / candidate
            for file, key in (("wrapper.json", "wrapper_sha256"), ("boundary_cut.json", "cut_sha256"), ("boundary.log", "log_sha256")):
                check_hash(interface / file, cut[key])
            if (read_json(interface / "boundary_cut.json") != cutpoints(read_json(interface / "wrapper.json"), candidate)
                    or (interface / "boundary_miter.sv").read_text(encoding="ascii") != miter(candidate)
                    or (cut["status"] == "PASS") != (cut["proof_exit"] == 0 and PASS in optional_text(interface / "boundary.log"))):
                raise ValueError(f"Compositional wrapper proof differs in {interface}")
        records[candidate] = {"code": model[candidate], **summary,
                              "compositional_registered_boundary": cut or None,
                              "stored_bits_per_payload_bit": model[candidate]["n"] / model[candidate]["k"]}
    qualified = all(set(row["symbolic_service"]) == {"0", "1", "2"}
                    and all(item["status"] == "PASS" for item in row["symbolic_service"].values())
                    and row["stored_fill_injection"]["status"] == "PASS"
                    and all(item["status"] == "PASS" for item in row["linear"].values())
                    and (row["four_cycle_bus"]["status"] == "PASS"
                         or (row["compositional_registered_boundary"] or {}).get("status") == "PASS")
                    for row in records.values())
    polar_flags = raw / "logic_proof_polar_flags"
    higher_weight = optional_json(polar_flags / "receipt.json")
    if higher_weight:
        check_hash(polar_flags / "prove_polar_detection.py", digest(CAMPAIGN / "prove_polar_detection.py"))
        check_hash(polar_flags / "polar_flags.log", higher_weight["log_sha256"])
        if ((polar_flags / "polar_flags.sv").read_text(encoding="ascii") != polar_flag_miter()
                or (higher_weight["status"] == "PASS") != (higher_weight["tool_exit"] == 0
                                                           and PASS in optional_text(polar_flags / "polar_flags.log"))):
            raise ValueError("Exact polar flag proof differs")
        polar = records["polar128"]
        if higher_weight["status"] == "PASS" and all(check["status"] == "PASS" for check in polar["linear"].values()):
            higher_weight["guaranteed_rejected_weights"] = list(range(2, polar["code"]["distance"] - 1))
    return {"stored_fills": FILL_PATTERNS, "candidates": records, "complete": qualified,
            "polar_higher_weight_flags": higher_weight or None}


def audit_storage_grid(raw):
    for model in read_json(raw / "run.json")["case_ids"].values():
        case = model["platform"]
        record = read_json(raw / case / "trials.json")
        trials = iter(record["trials"])

        def apply(doses, coupling=0, step=2):
            trial = next(trials)
            if (trial["charges_fc"], trial["coupling_ff"], trial["max_step_ps"]) != (list(doses), coupling, step):
                raise ValueError(f"Charge dose or solver time step differs in {case}")
            return trial["observation"]["states"] if trial["observation"] else None

        bracket = bracket_response(apply)
        if bracket != record["hold_bracket_fc"]:
            raise ValueError(f"Charge bracket differs in {case}")
        grid = tuple(product(COUPLING_FF, PARTITIONS)) if bracket else ()
        for (coupling, parts), point in zip(grid, record["partitions"], strict=True):
            doses = tuple(STRESS_MULTIPLIER * bracket[1] * fraction for fraction in parts)
            if (point["coupling_ff"], point["partitions"], point["states"]) != (coupling, parts, apply(doses, coupling)):
                raise ValueError(f"A paired-state stimulus differs in {case}")
        if next(trials, None) is not None:
            raise ValueError(f"Extra paired-state trial in {case}")


def storage_records(raw):
    if not (raw / "devices" / "run.json").is_file():
        return None
    audit_storage_grid(raw / "devices")
    result = derive_devices(raw / "devices")
    from psp_retry import derive_retry
    result["psp_recoveries"] = {}
    recoveries = {"osdi_only_build": "devices_psp_retry", "xspice_and_osdi_build": "devices_psp_retry_xspice",
                  "qualified_startup_protocol": "devices_psp_retry_startup"}
    for name, directory in recoveries.items():
        retry = raw / directory
        if (retry / "receipt.json").is_file():
            audit_storage_grid(retry)
            outcome = derive_retry(retry)
            check_hash(raw / "devices" / "ihp-sg13g2" / "trials.json", outcome["identity"]["original_ihp_receipt_sha256"])
            result["psp_recoveries"][name] = outcome
    sources = list(result["cases"].values())
    sources.extend(outcome["result"] for outcome in result["psp_recoveries"].values())
    proof = raw / "logic_proof_final"
    for row in sources:
        for partition in row["partitions"]:
            for candidate, mappings in partition["logical"].items():
                for mapping in mappings:
                    if mapping is None:
                        continue
                    payload = int(mapping["payload_hex"], 16)
                    clean = encode(candidate, payload)
                    vectors = [line(candidate, payload, clean ^ int(mask, 16), payload, flag)
                               for mask, flag in zip(mapping["word_fault_hex"], mapping["reacted_flags"], strict=True)]
                    graph = proof / candidate / "decoder.json"
                    outcome = inject(graph, candidate, vectors)
                    if outcome["status"] != "PASS":
                        raise ValueError("An RTL response differs from the device-derived mask replay")
                    mapping["elaborated_rtl_status"] = outcome["status"]
    return result


def carbon_at(row, mix, seconds, rate, duty, grid, idle):
    if not row["decision_eligible"]:
        return None
    windows = row["windows"]
    energies = {op: windows[op]["operation_energy_j"]["total"] for op in mix}
    idle_power = windows[idle]["power"]["total_w"]
    interval = deployment(seconds, duty, rate, grid, mix)
    requests = math.fsum(interval.operation_counts.values())
    active = math.fsum(energies[op] * count for op, count in interval.operation_counts.items())
    idle_total = (seconds - interval.active_seconds) * idle_power
    total = interval.carbon_kg(energies, idle_power)
    if not math.isclose(total, (active + idle_total) * grid / 3.6e6, rel_tol=1e-12):
        raise ValueError("Independent carbon calculation disagrees")
    rejected = interval.operation_counts.get("double", 0) if CANDIDATES[row["candidate"]]["double_service"] == "DETECT" else 0
    return {"completed_requests": requests, "successful_word_results": requests - rejected,
            "detected_rejected_reads": rejected, "idle_w": idle_power, "mean_active_j_per_request": active / requests,
            "active_j": active, "clocked_idle_j": idle_total, "operational_kgco2e": total,
            "operational_gco2e_per_billion_requests": total * 1e12 / requests}


def carbon_results(layouts):
    settings = CONTRACT["carbon"]
    grids, grid_hash = grid_factors()
    grids = {key: grids[key] for key in settings["grid_ids"]}
    sweep = tuple(product(settings["utilization"], grids.values(), settings["idle"]))
    reference = settings["reference_utilization"], grids["grid_mid"], settings["idle"][0]
    seconds = settings["lifetime_years"] * 365.25 * 86400
    rate = 1e9 / FLOW["period_ns"]
    caps = (0.0001, 0.001, 0.01)
    results = []
    for platform, view in product(FLOW["platform_order"], VIEWS):
        cohort = {row["candidate"]: row for row in layouts if row["platform"] == platform and row["view"] == view}
        for workload in ("word_delivery_mix", "stress_mix"):
            mix = settings[workload]
            per_code, costs, samples = {}, {}, {}
            for name, row in cohort.items():
                value = carbon_at(row, mix, seconds, rate, *reference)
                per_code[name] = value
                if value is None:
                    continue
                samples[name] = [carbon_at(row, mix, seconds, rate, *point)["operational_kgco2e"] for point in sweep]
                value["operational_range_kgco2e"] = [min(samples[name]), max(samples[name])]
                value["max_marginal_embodied_kgco2e_by_reference_cap"] = {
                    f"{cap:g}": cap - value["operational_kgco2e"] if value["operational_kgco2e"] <= cap else None
                    for cap in caps}
                if row["stdcell_area_um2"] is not None:
                    costs[name] = (row["stdcell_area_um2"], value["mean_active_j_per_request"], value["idle_w"])
            ties = []
            for a, b in combinations(samples, 2):
                same = CANDIDATES[a]["double_service"] == CANDIDATES[b]["double_service"]
                differences = [y - x for x, y in zip(samples[a], samples[b], strict=True)]
                ties.append({"implementation": a, "reference": b, "same_guaranteed_service": same,
                             "extra_embodied_kgco2e_to_tie": per_code[b]["operational_kgco2e"] - per_code[a]["operational_kgco2e"],
                             "extra_embodied_kgco2e_to_tie_range": [min(differences), max(differences)]})
            pareto = {}
            for service in ("DETECT", "CORRECT"):
                feasible = {name: value for name, value in costs.items() if CANDIDATES[name]["double_service"] == service}
                pareto[service] = list(pareto_front(feasible)) if feasible else []
            results.append({"platform": platform, "view": view, "workload": workload, "mix": mix,
                            "candidates": per_code, "embodied_ties": ties,
                            "pareto_within_service": pareto})
    return {"seconds": seconds, "active_requests_per_second": rate, "scenarios_per_layout_and_mix": len(sweep),
            "matched_service_mask_weights": [0, 1, 2],
            "reference_duty": reference[0], "reference_grid": "grid_mid", "reference_idle": reference[2],
            "grid_kgco2e_per_kwh": grids, "grid_source_sha256": grid_hash, "example_caps_kgco2e": caps,
            "comparisons": results, **UNAVAILABLE}


def floorplan_sensitivity(raw, source_hashes):
    study = raw / "floorplan_retry"
    record = optional_json(study / "run.json")
    if not record or not (study / "finished.json").is_file():
        return None
    platform, candidate = record["platform"], record["candidate"]
    check_hash(study / "floorplan_retry.py", digest(CAMPAIGN / "floorplan_retry.py"))
    check_hash(raw / "layouts" / platform / candidate / "case.json", record["parent_case_sha256"])
    case = study / "layouts" / platform / candidate
    config = optional_text(case / "config.mk").splitlines()
    if (f"export CORE_UTILIZATION = {record['core_utilization_percent']}" not in config
            or f"export PLACE_DENSITY = {record['place_density']}" not in config):
        raise ValueError("Density retry configuration differs")
    rows = list(normalize_case(study, platform, candidate, source_hashes).values())
    carbon = [row for row in carbon_results(rows)["comparisons"] if row["platform"] == platform]
    return {"identity": record, "layouts": rows, "metal_fill": matched_fill(study, rows), "carbon": carbon}


def derive(raw):
    run = read_json(raw / "layout_run.json")
    if run["campaign"] != CONTRACT["id"] or run["image"] != FLOW["image"]:
        raise ValueError("Different physical campaign identity")
    for path, sha in run["source_sha256"].items():
        check_hash(raw / "inputs" / path, sha)
    for name in CONTROLS:
        check_hash(CAMPAIGN / name, run["source_sha256"][name])
    replay = read_json(raw / "activity_controls" / "receipt.json")
    if set(replay["source_sha256"]) != set(REPLAY_CONTROLS):
        raise ValueError("Unexpected activity control list")
    for name, sha in replay["source_sha256"].items():
        check_hash(raw / "activity_controls" / name, sha)
        check_hash(CAMPAIGN / name, sha)
    cases = [row for platform, candidate in product(FLOW["platform_order"], CANDIDATES)
             for row in normalize_case(raw, platform, candidate, run["source_sha256"]).values()]
    return {"campaign": CONTRACT["id"], "tool_image": run["image"], "contract_sha256": digest(CAMPAIGN / "contract.json"),
            "logic": logic_records(raw), "devices": storage_records(raw), "layouts": cases,
            "metal_fill": matched_fill(raw, cases), "timing_sensitivity": timing_controls(raw, cases), "carbon": carbon_results(cases),
            "floorplan_sensitivity": floorplan_sensitivity(raw, run["source_sha256"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_json(args.output, derive(args.raw))


if __name__ == "__main__":
    main()
