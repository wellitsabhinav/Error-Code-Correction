#!/usr/bin/env python3
"""Repeat the IHP pair experiment with an OSDI-enabled ngspice build."""

import argparse
from datetime import timedelta
from pathlib import Path
import shutil

from layout import CAMPAIGN, CONTRACT, FLOW, digest, guest_path, read_json, remaining, run_logged, utcnow, wsl, write_json
from pair_physics import COUPLING_FF, IHP, PARTITIONS, STRESS_MULTIPLIER, bracket_response, derive, interpret, pair_deck


LEGACY_CONTROL_SHA256 = "34df540a11042894710689e1904279ee4b059a65ec801ebebdfcc90d3c01e558"
BUDGET_SECONDS = 330
PDK_REVISION = "e73adb4045731ddec21634146d536380057f6a26"
OPENVAF_SHA256 = "6918195bc6cca54016095923bea190f7a1d96dd8b062104c602e8c28578cb5e3"
PSP_FILES = ("cornerMOSlv.lib", "sg13g2_moslv_mod.lib", "sg13g2_moslv_parm.lib", "sg13g2_moslv_mismatch.lib",
             "sg13g2_moslv_mod_mismatch.lib", "sg13g2_moslv_stat.lib")
OSDI_FILES = ("psp103.osdi", "psp103_nqs.osdi")


def run(output, parent, build, pdk, tools, startup_command):
    started = utcnow()
    deadline = started + timedelta(seconds=BUDGET_SECONDS)
    output.mkdir(parents=True)
    if digest(tools / "openvaf-23.5" / "openvaf") != OPENVAF_SHA256:
        raise ValueError("Unexpected OpenVAF identity")
    models = output / "models" / "ihp"
    models.mkdir(parents=True)
    model_root = pdk / "libs.tech" / "ngspice" / "models"
    for name in PSP_FILES:
        shutil.copyfile(model_root / name, models / name)
    for name in OSDI_FILES:
        shutil.copyfile(tools / name, models / name)
    shutil.copytree(pdk / "libs.tech" / "verilog-a" / "psp103", output / "models" / "verilog-a")
    for name in PSP_FILES[:3] + OSDI_FILES:
        if digest(models / name) != digest(parent / "models" / "ihp" / name):
            raise ValueError(f"PSP retry would change the prior model input {name}")
    for source in (CAMPAIGN / "contract.json", CAMPAIGN / "pair_physics.py", Path(__file__)):
        shutil.copyfile(source, output / source.name)
    build_artifacts = tuple(build / name for name in ("install/bin/ngspice", "upstream.sha256", "build_upstream.log", "flags.txt"))
    binary, source_hash, build_log, flags = build_artifacts
    for path in build_artifacts[1:]:
        shutil.copyfile(path, output / path.name)
    if "--enable-osdi" not in flags.read_text().splitlines() or "--enable-predictor" not in flags.read_text().splitlines():
        raise ValueError("The PSP solver build lacks the declared configure flags")
    write_json(output / "run.json", {"started_utc": started.isoformat(), "deadline_utc": deadline.isoformat(),
                                     "solvers": {"ngspice_osdi": digest(binary)}, "case_ids": {IHP["platform"]: IHP},
                                     "model_sha256": {p.relative_to(output).as_posix(): digest(p)
                                                      for p in sorted(models.parent.rglob("*")) if p.is_file()}})
    case = output / IHP["platform"]
    case.mkdir()
    (case / "models").symlink_to("../models", target_is_directory=True)
    startup = "* Isolated OSDI startup\nset osdi_enabled\n" + "".join(f"{startup_command} /raw/models/ihp/{name}\n" for name in OSDI_FILES)
    (case / "spinit").write_text(startup, encoding="ascii", newline="\n")
    trials = []

    def apply(doses, coupling=0, step=2):
        work = case / f"trial_{len(trials):03d}"
        work.mkdir()
        (work / "pair.cir").write_text(pair_deck(IHP, doses, coupling, step), encoding="ascii", newline="\n")
        seconds = remaining(deadline, 30)
        code = None
        if seconds > 3:
            command = wsl("docker", "run", "--rm", "--pull", "never", "--network", "none", "--cpus", "1",
                          "--memory", "450m", "--memory-swap", "450m", "--pids-limit", "64",
                          "--volume", f"{guest_path(output)}:/raw", "--volume", f"{guest_path(build / 'install')}:/solver:ro",
                          "--workdir", f"/raw/{IHP['platform']}/{work.name}", "--env", f"SPICE_SCRIPTS=/raw/{IHP['platform']}",
                          "--env", "LC_ALL=C", "--entrypoint", "/usr/bin/timeout", FLOW["image"], "--kill-after=2s",
                          f"{seconds - 3}s", "/solver/bin/ngspice", "-n", "-b", "pair.cir")
            code = run_logged(command, work / "solver.log", seconds)
        obs = interpret(work, IHP, code)
        trials.append({"trial": work.name, "charges_fc": doses, "coupling_ff": coupling, "max_step_ps": step,
                       "exit": code, "observation": obs})
        return obs["states"] if obs else None

    bracket = bracket_response(apply)
    points = []
    if bracket:
        amplitude = STRESS_MULTIPLIER * bracket[1]
        for coupling in COUPLING_FF:
            for parts in PARTITIONS:
                observed = apply(tuple(amplitude * fraction for fraction in parts), coupling)
                points.append({"trial": trials[-1]["trial"], "partitions": parts, "coupling_ff": coupling, "states": observed})
    write_json(case / "trials.json", {"case": IHP, "hold_bracket_fc": bracket, "partitions": points, "trials": trials})
    write_json(output / "receipt.json", {"campaign": CONTRACT["id"], "identity": "ihp_psp_osdi_retry_r1",
                                         "image": FLOW["image"], "pdk_commit": PDK_REVISION, "startup_command": startup_command,
                                         "openvaf_sha256": OPENVAF_SHA256, "binary_sha256": digest(binary),
                                         "source_checksum_record_sha256": digest(source_hash), "build_log_sha256": digest(build_log),
                                         "flags_sha256": digest(flags), "original_ihp_receipt_sha256": digest(parent / IHP["platform"] / "trials.json")})
    print("IHP PSP103", bracket, len(points), "pair trials", flush=True)


def derive_retry(raw):
    record = read_json(raw / "receipt.json")
    source = raw / "psp_retry.py"
    control = digest(source)
    if (record["pdk_commit"] != PDK_REVISION or record["openvaf_sha256"] != OPENVAF_SHA256
            or control not in (digest(Path(__file__)), LEGACY_CONTROL_SHA256)):
        raise ValueError("The IHP retry control or PDK identity differs")
    command = record.get("startup_command", "pre_osdi")
    startup = (raw / IHP["platform"] / "spinit").read_text(encoding="ascii").splitlines()
    if command not in ("osdi", "pre_osdi") or startup[2:] != [f"{command} /raw/models/ihp/{name}" for name in OSDI_FILES]:
        raise ValueError("The archived OSDI startup differs from the declared protocol")
    for path, key in (("build_upstream.log", "build_log_sha256"), ("upstream.sha256", "source_checksum_record_sha256"),
                      ("flags.txt", "flags_sha256")):
        if digest(raw / path) != record[key]:
            raise ValueError(f"Solver build provenance differs at {path}")
    result = derive(raw)["cases"][IHP["platform"]]
    return {"identity": record, "result": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("output", "parent", "build", "pdk", "tools"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--startup", choices=("pre_osdi", "osdi"), default="pre_osdi")
    options = parser.parse_args()
    run(*(getattr(options, field).resolve() for field in ("output", "parent", "build", "pdk", "tools")), options.startup)
