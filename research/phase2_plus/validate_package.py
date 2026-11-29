"""Check the published Phase II+ numerical and figure receipts without edits."""

import csv
import json
from pathlib import Path
import re
import subprocess

from run_campaign import CONTRACT, PACKAGE, REPO, digest, read_json


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def validate_links():
    tracked = set(subprocess.check_output(["git", "ls-tree", "-r", "--name-only", "HEAD"], cwd=REPO,
                                         text=True).splitlines())
    for markdown in PACKAGE.rglob("*.md"):
        for target in re.findall(r"\]\(([^)]+)\)", markdown.read_text(encoding="utf-8")):
            if "://" in target or target.startswith("#"):
                continue
            local = (markdown.parent / target.split("#", 1)[0]).resolve()
            require(local.is_relative_to(REPO), f"Link escapes repository: {markdown.name}, {target}")
            relative = local.relative_to(REPO).as_posix()
            require(local.exists() or relative in tracked or any(p.startswith(relative + "/") for p in tracked),
                    f"Missing link: {markdown.name}, {target}")


def validate():
    derived = PACKAGE / "processed"
    figures = PACKAGE / "figures"
    manifest = read_json(figures / "manifest.json")
    for folder, records in ((derived, manifest["inputs"]), (figures, manifest["figures"])):
        for name, checksum in records.items():
            path = folder / name
            require(Path(name).name == name and path.is_file() and digest(path) == checksum,
                    f"Published file differs: {name}")
    state = read_json(derived / "campaign_registry.json")
    require(state["contract_sha256"] == digest(CONTRACT), "Campaign contract changed")
    require(state["current_job"] is None, "Published campaign still has an active worker")
    with (derived / "estimator_comparison.csv").open(encoding="utf-8", newline="") as stream:
        methods = list(csv.DictReader(stream))
    require(all(row["energy_pj"] == "" for row in methods if row["method"] == "C")
            and sum(row["method"] == "C" for row in methods) == 2, "Method C must remain unavailable")
    with (derived / "reconstructed_workload_energy.csv").open(encoding="utf-8", newline="") as stream:
        workloads = list(csv.DictReader(stream))
    require(len(workloads) == 26 and all(row["scoreboard_completed"] == "1000" for row in workloads),
            "Reconstructed workload cohort differs")
    summary = read_json(derived / "scenario_summary.json")
    require((summary["date_primary_scenario_cells"], summary["sram_primary_scenario_cells"],
             summary["sram_historical_energy_records"]) == (1575, 420, 40), "Scenario population differs")
    require(summary["sky130_matched_inventory"] is None
            and summary["sram_whole_memory_lifecycle_preference"] is None, "Missing carbon evidence was promoted")
    validate_links()
    print(json.dumps({"status": "PASS", "derived_file_receipts": len(manifest["inputs"]),
                      "vector_file_receipts": len(manifest["figures"]), "workload_rows": len(workloads)}, indent=2))


if __name__ == "__main__":
    validate()
