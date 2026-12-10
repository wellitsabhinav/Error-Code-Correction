"""Verify the public tables, timing gates, activity admission and provenance."""

import argparse
import csv
from decimal import Decimal
import json
from pathlib import Path

from common import CONTRACT, CONTRACT_FILE, DEFAULT_RAW, digest, read_json
from publish import INDEX, OUTPUT, TABLES, snapshot


def csv_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if not set(INDEX) <= set(reader.fieldnames or ()):
            raise ValueError(f"Missing evidence fields in {path.name}")
        return list(reader)


def check(out, raw=None):
    manifest = read_json(out / "manifest.json")
    names = {name + ".csv" for name in TABLES} | {"research_decision.json"}
    if set(manifest["published_sha256"]) != names or manifest["contract_sha256"] != digest(CONTRACT_FILE):
        raise ValueError("Phase III package inventory or input contract mismatch")
    if any(digest(out / name) != key for name, key in manifest["published_sha256"].items()):
        raise ValueError("Published result bytes conflict with the package manifest")
    figures = out.parent / "figures"
    figure_manifest = figures / "manifest.json"
    if figure_manifest.is_file():
        plots = read_json(figure_manifest)
        if (plots["source_results_manifest_sha256"] != digest(out / "manifest.json")
                or any(digest(figures / name) != key for name, key in plots["figures_sha256"].items())):
            raise ValueError("Published figures differ from their recorded inputs or SVG hashes")
    if raw:
        for relative, key in manifest["raw_receipts"].items():
            path = (raw / relative).resolve()
            if not path.is_relative_to(raw.resolve()) or digest(path) != key:
                raise ValueError(f"Raw receipt invalid: {relative}")
        snapshot(raw)  # Read and verify the actual producer artifacts.
    physical = {row["physical_identity"]: row for row in csv_rows(out / "physical_results.csv")}
    formal = {row.get("candidate_id"): row for row in csv_rows(out / "formal_qualification.csv")
              if row.get("status") == "PASS"}
    for row in physical.values():
        if row["eligibility"] != "ADMITTED":
            continue
        if (row["route_complete"] != "True" or row["setup_pass"] != "True" or row["hold_pass"] != "True"
                or any(Decimal(row[key]) != 0 for key in (
                    "detail_route_drc_markers", "setup_violations", "hold_violations"))
                or min(Decimal(row["setup_wns_ns"]), Decimal(row["hold_wns_ns"])) < 0):
            raise ValueError(f"Admitted route violates a gate: {row['physical_identity']}")
        if row["group"] != "Phase II+ reused" and any(
            not row.get(key) or Decimal(row[key]) != 0 for key in ("setup_tns_ns", "hold_tns_ns")
        ):
            raise ValueError("Admitted new route lacks zero setup or hold TNS")
        if row["candidate_id"].startswith("p3-") and row["candidate_id"] not in formal:
            raise ValueError("Generated physical result lacks a passing proof")
    for row in csv_rows(out / "energy_results.csv"):
        if row["method"] == "C" and row.get("energy_pj"):
            raise ValueError("Method C remains unavailable")
        if row["method"] != "B" or row["eligibility"] != "ADMITTED":
            continue
        if (physical[row["physical_identity"]]["eligibility"] != "ADMITTED"
                or row["primary_activity_match"] != "True" or Decimal(row["unknown_bit_time_ps"]) != 0
                or Decimal(row["direct_pin_fraction"]) < Decimal(str(CONTRACT["workloads"]["min_direct_pin_fraction"]))):
            raise ValueError("Ineligible Method B row")
        count = (int(row["completed_pairs"]) if row["completed_pairs"] else
                 int(row["completed_writes"]) + int(row["completed_reads"]))
        if count and abs(Decimal(row["energy_pj"]) -
                         Decimal(row["total_w"]) * Decimal(row["window_ps"]) / count) > Decimal("0.000000001"):
            raise ValueError("Method B energy disagrees with observed transactions")
        if not count and row["energy_pj"]:
            raise ValueError("Idle power has no operation-energy denominator")
    status = read_json(out / "research_decision.json")
    if set(status["artifacts"]) != names - {"research_decision.json"}:
        raise ValueError("Research decision inventory is incomplete")
    return {"validated_files": len(names), "routes": len(physical),
            "raw_receipts": len(manifest["raw_receipts"]) if raw else None,
            "publication_decision": status["publication_decision"]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--results", type=Path, default=OUTPUT)
    cli.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    cli.add_argument("--verify-raw", action="store_true")
    args = cli.parse_args()
    print(json.dumps(check(args.results, args.raw.resolve() if args.verify_raw else None), indent=2))


if __name__ == "__main__":
    main()
