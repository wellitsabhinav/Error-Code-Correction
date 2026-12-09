#!/usr/bin/env python3
"""Pack or check the detached GREENS workload and SRAM device evidence."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
import zipfile

from analyze_study import analyze, normalize
from measure_cells import derive
from measure_workload import CAMPAIGN, digest, read_json
from retry_gf180 import derive_retry
from timing_sensitivity import derive as derive_timing


PARENT_ARCHIVE = "parent/open_node_ecc_leakage_evidence.zip"
MANIFEST = "manifest.json"
LOCK = CAMPAIGN / "evidence.sha256"


def pack(destination, parent, workload, cells, audits):
    sources = {PARENT_ARCHIVE: parent}
    for prefix, root in (("workload", workload), ("devices", cells), ("audit", audits)):
        entries = sorted(path for path in root.rglob("*") if path.is_file())
        if not entries:
            raise ValueError(f"Empty evidence directory {root}")
        for path in entries:
            sources[f"{prefix}/{path.relative_to(root).as_posix()}"] = path
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        manifest = {}
        for key, path in sorted(sources.items()):
            data = path.read_bytes()
            manifest[key] = hashlib.sha256(data).hexdigest()
            archive.writestr(key, data)
        archive.writestr(MANIFEST, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(digest(destination), destination.name)


def unseal(evidence, raw):
    with zipfile.ZipFile(evidence) as archive:
        manifest = json.loads(archive.read(MANIFEST))
        names = archive.namelist()
        if len(names) != len(manifest) + 1 or set(names) != {*manifest, MANIFEST}:
            raise ValueError("Archive members differ from the manifest")
        for key, sha in manifest.items():
            name = PurePosixPath(key)
            if name.is_absolute() or ".." in name.parts or "\\" in key or ":" in key or name.as_posix() != key:
                raise ValueError(f"Invalid evidence path {key}")
            data = archive.read(key)
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError(f"Evidence entry SHA-256 differs for {key}")
            dest = raw.joinpath(*name.parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    return len(manifest)


def verify(archive):
    if digest(archive) != LOCK.read_text(encoding="ascii").split()[0]:
        raise ValueError("Detached evidence archive SHA-256 differs")
    with TemporaryDirectory(prefix="greens-workload-") as directory:
        raw = Path(directory)
        entries = unseal(archive, raw)
        workload = normalize(raw / PARENT_ARCHIVE, raw / "workload")
        device = derive(raw / "devices")
        gf180 = derive_retry(raw / "audit" / "gf180_native_wsl")
        timing = derive_timing(raw / PARENT_ARCHIVE, raw / "audit" / "fixed_route_timing")
        results = {"workload_results.json": workload, "deployment_results.json": analyze(workload),
                   "device_results.json": device, "timing_results.json": timing,
                   "gf180_storage_retry_results.json": gf180}
    for filename, result in results.items():
        if result != read_json(CAMPAIGN / filename):
            raise ValueError(f"Derived evidence differs from {filename}")
    corner_windows = sum(window["qualified"] for case in workload["cases"] for window in case["windows"].values())
    trials = sum(case["trials"] for case in device["cases"]) + gf180["trials"]
    print(f"Verified {entries} archived entries, {corner_windows} corner-windows, "
          f"{len(timing['cases'])} extra clock checks and {trials} circuit trials")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="mode", required=True)
    make = subparsers.add_parser("pack")
    for name in ("parent", "workload", "cells", "audits", "destination"):
        make.add_argument(name, type=Path)
    check = subparsers.add_parser("check")
    check.add_argument("archive", type=Path)
    args = parser.parse_args()
    if args.mode == "pack":
        pack(args.destination, args.parent, args.workload, args.cells, args.audits)
    else:
        verify(args.archive)


if __name__ == "__main__":
    main()
