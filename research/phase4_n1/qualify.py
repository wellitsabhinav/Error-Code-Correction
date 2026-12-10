"""Run the static input leakage controls in the pinned Phase III ORFS image."""

import json
import math
import re

from preflight import HERE, PHYSICAL, RAW, check_campaign, digest, read_json
from common import container, run_logged, worker_lock, write_json
from liberty import leakage_value, self_check

INSTANCES = {"u_nand": ("nand2_1", lambda a, b: 1 - (a & b)),
             "u_xor": ("xor2_1", lambda a, b: a ^ b),
             "u_xnor": ("xnor2_1", lambda a, b: 1 - (a ^ b))}


def observations(directory):
    self_check()
    library = read_json(directory / "cells.json")
    scale = library["units"]["watts_per_unit"]
    rows = []
    for a, b in ((0, 0), (0, 1), (1, 0), (1, 1)):
        receipt = directory / f"state_{a}{b}.log"
        log = receipt.read_text(encoding="utf8")
        if re.search(r"(?m)^\s*(?:Error:|\[ERROR)", log):
            raise ValueError(f"OpenSTA failed for {receipt.name}")
        for name, (suffix, function) in INSTANCES.items():
            cell_name = "sky130_fd_sc_hd__" + suffix
            cell = library["cells"][cell_name]
            values = {"A": a, "B": b}
            expected = leakage_value(cell, values, scale)
            # Per-instance report lists internal, switching, leakage and total.
            match = re.search(rf"(?m)^\s*([.\deE+-]+)\s+([.\deE+-]+)\s+"
                              rf"([.\deE+-]+)\s+([.\deE+-]+)\s+{name}\s*$", log)
            observed = float(match[3]) if match else None
            static = match is not None and float(match[1]) == float(match[2]) == 0
            rows.append({
                "cell": cell_name, "instance": name, "input_A": a, "input_B": b,
                "expected_output": function(a, b), "table_unit": library["units"]["table_leakage_unit"],
                "liberty_table_value": expected / scale,
                "independent_leakage_w": expected, "opensta_leakage_w": observed,
                "cell_average_leakage_w": cell["default_leakage_w"], "static_no_dynamic_power": static,
                "status": ("PASS" if static and math.isclose(expected, observed, rel_tol=1e-5, abs_tol=1e-16)
                           else "MISMATCH_OR_UNAVAILABLE"),
                "liberty_sha256": PHYSICAL["liberty_sha256"], "pvt": PHYSICAL["pvt"],
                "source": f"{directory.relative_to(RAW).as_posix()}/{receipt.name}",
                "source_sha256": digest(receipt),
            })
    return rows


def qualify():
    check_campaign()
    with worker_lock(RAW, "s00"):
        for attempt in range(1, 10):
            directory = RAW / f"s00-{attempt:02d}"
            if (directory / "qualification.json").exists():
                record = read_json(directory / "qualification.json")
                for name, sha in record["artifacts"].items():
                    if digest(directory / name) != sha:
                        raise ValueError(f"Modified S00 artifact: {name}")
                return record
            if not directory.exists():
                break
        else:
            raise ValueError("No available S00 attempt directory")
        directory.mkdir()
        command = container("greens-p4-s00", 90, "/phase4/qualify.sh",
                            mounts=((HERE, "/phase4:ro"), (directory, "/campaign-run")),
                            args=(PHYSICAL["liberty_sha256"],))
        if run_logged(command, directory / "qualification.log", 115) != 0:
            raise ValueError(f"S00 execution failed. Inspect {directory / 'qualification.log'}")
        rows = observations(directory)
        record = {
            "image": PHYSICAL["image"], "liberty_sha256": PHYSICAL["liberty_sha256"],
            "static_opensta_agreement": all(row["status"] == "PASS" for row in rows),
            "attempt": directory.name, "rows": rows,
            "artifacts": {item.name: digest(item) for item in sorted(directory.iterdir()) if item.is_file()},
        }
        write_json(directory / "qualification.json", record)
        return record


if __name__ == "__main__":
    print(json.dumps(qualify(), indent=2))
