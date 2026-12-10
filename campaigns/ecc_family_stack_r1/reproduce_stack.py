#!/usr/bin/env python3
"""Seal the detached raw data or reproduce the published cross-stack derivation."""

import argparse
import json
from pathlib import Path, PurePosixPath
import shutil
from tempfile import TemporaryDirectory
import zipfile

from derive_stack import derive
from layout import CAMPAIGN, CONTRACT, CANDIDATES, FLOW, digest, read_json, write_json


def layout_members(case):
    identity = case / "case.json"
    if not identity.is_file():
        raise ValueError(f"Missing the attempted layout receipt at {case}")
    row = read_json(identity)
    names = {identity, *(case / name for name in ("config.mk", "tool-inputs.sha256") if (case / name).is_file())}
    names.update(p for p in case.iterdir() if p.is_file() and p.suffix in {".log", ".json", ".exit"})
    for view in row["layout_views"].values():
        names.update(case / name for name in view["sha256"])
    # Preserve detailed stage logs and metrics even when a final layout failed.
    for branch in ("unfilled", "filled"):
        names.update(p for p in (case / branch / "logs").rglob("*") if p.is_file())
        if row["layout_views"][branch]["exit"] not in (0, None) or row["tool_exit"] == 124:
            stages = case / branch / "results"
            for file in ("5_1_grt.odb", "5_1_grt.sdc"):
                names.update(p for p in stages.rglob(file) if p.is_file())
        names.update(p for p in (case / branch / "reports").rglob("*drc.rpt") if p.is_file())
    return names


def selected(raw):
    paths = {raw / name for name in ("layout_run.json", "layout_finished.json", "activity_finished.json")}
    roots = {"inputs", "activity", "activity_controls", "cell_models", "devices", "devices_psp_retry", "devices_psp_retry_xspice",
             "devices_psp_retry_startup", "logic_proof_final", "timing_sensitivity"}
    roots.update(p.name for p in raw.glob("logic_proof*") if p.is_dir())
    study = raw / "floorplan_retry"
    if (study / "finished.json").is_file():
        record = read_json(study / "run.json")
        paths.update(study / name for name in ("run.json", "finished.json", "floorplan_retry.py"))
        paths.update(layout_members(study / "layouts" / record["platform"] / record["candidate"]))
        roots.update(("floorplan_retry/activity", "floorplan_retry/cell_models"))
    for name in roots:
        paths.update(p for p in (raw / name).rglob("*") if p.is_file() and not p.is_symlink())
    for platform in FLOW["platform_order"]:
        for implementation in CANDIDATES:
            paths.update(layout_members(raw / "layouts" / platform / implementation))
    return sorted(paths)


def seal(raw, target):
    if target.exists():
        raise FileExistsError(target)
    if not (raw / "layout_finished.json").is_file():
        raise ValueError("The physical runner has not closed the declared layout cohort")
    paths = selected(raw)
    manifest = {"campaign": CONTRACT["id"], "files": {path.relative_to(raw).as_posix(): digest(path) for path in paths}}
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
        for path in paths:
            archive.write(path, path.relative_to(raw).as_posix())
        archive.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
    return {"campaign": CONTRACT["id"], "archive_sha256": digest(target), "members": len(paths),
            "archive_bytes": target.stat().st_size}


def unpack(source, target, lock):
    if digest(source) != lock["archive_sha256"] or source.stat().st_size != lock["archive_bytes"]:
        raise ValueError("The archive differs from the evidence lock")
    with zipfile.ZipFile(source) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        files = manifest["files"]
        actual = archive.namelist()
        if (manifest["campaign"] != CONTRACT["id"] or lock["campaign"] != CONTRACT["id"]
                or len(files) != lock["members"] or len(actual) != len(set(actual))
                or set(actual) != {"manifest.json"} | files.keys()):
            raise ValueError("The detached artifact inventory differs")
        for name, sha in files.items():
            path = PurePosixPath(name)
            if not path.parts or path.is_absolute() or any(part in (".", "..") or ":" in part or "\\" in part for part in path.parts):
                raise ValueError(f"Invalid evidence path {name}")
            result = target.joinpath(*path.parts)
            result.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(name) as read, result.open("xb") as write:
                shutil.copyfileobj(read, write)
            if digest(result) != sha:
                raise ValueError(f"Member SHA-256 differs for {name}")


def check(source, lock, expected):
    with TemporaryDirectory(prefix="greens-family-check-") as scratch:
        raw = Path(scratch)
        unpack(source, raw, read_json(lock))
        actual = derive(raw)
    if json.loads(json.dumps(actual, allow_nan=False)) != read_json(expected):
        raise ValueError("Derived evidence differs from the tracked results")
    print("Cross-stack evidence archive and derived results verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    pack = commands.add_parser("pack")
    pack.add_argument("raw", type=Path)
    pack.add_argument("archive", type=Path)
    pack.add_argument("lock", type=Path)
    inspect = commands.add_parser("check")
    inspect.add_argument("archive", type=Path)
    inspect.add_argument("--lock", default=CAMPAIGN / "evidence_lock.json", type=Path)
    inspect.add_argument("--expected", default=CAMPAIGN / "results.json", type=Path)
    args = parser.parse_args()
    if args.action == "pack":
        if args.lock.exists():
            raise FileExistsError(args.lock)
        write_json(args.lock, seal(args.raw.resolve(), args.archive))
    else:
        check(args.archive, args.lock, args.expected)


if __name__ == "__main__":
    main()
