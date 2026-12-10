"""Replay archived D1 Method B on the original route to get per-instance power."""

import argparse
import math
import re

from preflight import CONTRACT, HERE, PHYSICAL, PARENT, RAW, SCREEN_RAW, check_campaign, digest, read_json
from common import container, run_logged, worker_lock, write_json
from evidence import Archive
from mapped import net_name

POWER = re.compile(r"(?m)^\s*([.\deE+-]+)\s+([.\deE+-]+)\s+([.\deE+-]+)\s+([.\deE+-]+)\s+(\S+)\s*$")


def replay(stage):
    check_campaign()
    archive = Archive()
    control = archive.control("D1")
    workload_names = CONTRACT["screen"][stage]
    for name in workload_names:
        archive.trace(name, {"D1": control})
    with worker_lock(RAW, "method-b-replay"):
        for index in range(1, 10):
            directory = RAW / f"replay-{stage}-{index:02d}"
            receipt = directory / "replay.json"
            if receipt.exists():
                for file, sha in read_json(receipt)["artifacts"].items():
                    if digest(directory / file) != sha:
                        raise ValueError(f"Superseded Method B cone evidence: {file}")
                return directory
            if not directory.exists():
                break
        else:
            raise ValueError("No available Method B replay attempt directory")
        directory.mkdir()
        command = container("greens-p4-method-b", 120, "/phase4/replay.sh", mounts=(
            (HERE, "/phase4:ro"), (PARENT, "/phase3:ro"), (directory, "/campaign-run"),
        ), args=(control["job"], PHYSICAL["liberty_sha256"], *workload_names))
        if run_logged(command, directory / "replay.log", 145) != 0:
            raise ValueError(f"Method B replay failed. Inspect {directory / 'replay.log'}")
        for name in workload_names:
            result, _ = archive.activity(control, name)
            instance_power(directory, name, result["results"]["B"])
        write_json(receipt, {
            "physical_identity": control["job"], "parent_layout": control["route"]["artifact_sha256"],
            "artifacts": {file.name: digest(file) for file in sorted(directory.iterdir()) if file.is_file()},
        })
        return directory


def instance_power(directory, name, method_b):
    lines = (directory / f"{name}.rpt").read_text(encoding="ascii")
    if ":nan" in lines.lower():
        raise ValueError(f"Invalid power in {name}")
    powers = {net_name(row[-1]): tuple(map(float, row[:4])) for row in POWER.findall(lines)}
    log = (directory / f"{name}.log").read_text(encoding="utf-8")
    total = re.search(r"(?m)^Total\s+[.\deE+-]+\s+[.\deE+-]+\s+[.\deE+-]+\s+([.\deE+-]+)", log)
    observed_vcd = re.findall(r"(?m)^vcd\s+(\d+)$", log)
    expected = str(method_b["annotation_before"]["vcd"])
    if (total is None or observed_vcd != [expected, expected] or not powers
            or not math.isclose(float(total[1]), method_b["total_w"], rel_tol=2e-5)
            or not math.isclose(math.fsum(row[3] for row in powers.values()),
                                method_b["total_w"], rel_tol=2e-5)):
        raise ValueError(f"Method B {name} replay did not reconcile with the archived power")
    return powers


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("development", "held_out"))
    args = parser.parse_args()
    if args.stage == "held_out" and not (SCREEN_RAW / "selection.json").is_file():
        raise ValueError("Freeze the selection before replaying held-out activity")
    print(replay(args.stage))
