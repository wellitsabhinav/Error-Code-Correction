"""Qualify a same-code write-isolated codec on the frozen SRAM22 interface."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from common import (CONTRACT, DEFAULT_RAW, REPO, digest, guest_path, read_json, run_logged, state,
                    worker_lock, write_json, wsl)
from formal import qualify
from matrix import minimum
from physical import run_job
from power import frozen_dependencies
from rtl import construct, emit
from workload import development_batches

HISTORICAL = "campaigns/iscas_sustainability_extension/memory_compiler"
ATTEMPT6 = f"{HISTORICAL}/gate3_attempt06_replacement_sram_backend_qualification"
ATTEMPT7 = f"{HISTORICAL}/gate3_attempt07_sram22_matched_physical_closure"
BASE = CONTRACT["parent_commit"]
MACROS = ("sram22_256x64m4w8", "sram22_256x8m8w1")
ORIGINAL_RTL = (
    "hsiao_secded_72_64_v1_encoder.sv",
    "hsiao_secded_72_64_v1_syndrome.sv",
    "hsiao_secded_72_64_v2_algorithmic_decoder.sv",
    "ecc_sram_256x72_sram22.sv",
)
SETTINGS = (
    "openroad/common.mk", "openroad/e0/config.mk", "openroad/e0/constraint.sdc",
    "openroad/e0/macro_placement.tcl", "openroad/pdn_sram22.tcl", "openroad/pre_io_placement.tcl",
)


def blob(path):
    return subprocess.check_output(["git", "cat-file", "blob", f"{BASE}:{path}"], cwd=REPO)


def exact_write(path, content):
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError(f"Conflicting SRAM integration input: {path}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def frozen_input(data, expected, name):
    """Materialize a byte-exact copy in Phase III staging and preserve the Git identity."""
    git_hash = hashlib.sha256(data).hexdigest()
    if git_hash == expected:
        return data, {"git_blob_raw_sha256": git_hash, "staged_sha256": expected, "mode": "direct"}
    checkout = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    if hashlib.sha256(checkout).hexdigest() != expected:
        raise ValueError(f"Frozen input hash conflict beyond exact checkout materialization: {name}")
    return checkout, {"git_blob_raw_sha256": git_hash, "staged_sha256": expected,
                      "mode": "CRLF checkout reproduces the exact recorded hash",
                      "direct_intake_status": "HASH_CONFLICT"}


def stage(root, architecture, candidate=None):
    directory = root / "sram22" / architecture / "source"
    manifest = {item["path"]: item["sha256"] for item in
                json.loads(blob(f"{ATTEMPT7}/ATTEMPT07_EVIDENCE_MANIFEST.json"))["files"]}
    assets = [*SETTINGS, *(f"rtl/{filename}" for filename in ORIGINAL_RTL)]
    assets.extend(f"source_checkout/{macro}/{name}" for macro in MACROS
                  for name in (f"{macro}.v", f"{macro}.lef", f"{macro}_tt_025C_1v80.lib"))
    materialization = {}
    for path in assets:
        data = blob(f"{ATTEMPT7}/{path}")
        data, materialization[path] = frozen_input(data, manifest[path], path)
        exact_write(directory / path, data)
    exact_write(directory.parent / "input-materialization.json",
                (json.dumps(materialization, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    config = (directory / "openroad/e0/config.mk").read_text(encoding="ascii")
    config = config.replace("export DESIGN_NICKNAME = attempt07_e0", "export DESIGN_NICKNAME = e0_sram22_top")
    config = config.replace(f"/work/{ATTEMPT7}/openroad/common.mk", "/rev2-repo/settings.mk")
    config = config[:config.index("export ADDITIONAL_GDS")] + config[config.index("export DIE_AREA"):]
    common = (directory / "openroad/common.mk").read_text(encoding="ascii")
    common = common.replace(f"/work/{ATTEMPT7}", "/rev2-repo")
    exact_write(directory / "settings.mk", common.encode("ascii"))
    wrapper = directory / "rtl" / ORIGINAL_RTL[-1]
    wrapper_impl = wrapper
    if candidate is not None:
        original = wrapper.read_text(encoding="ascii")
        changed = original.replace("hsiao_secded_72_64_v1_encoder u_encoder", "p3_sram_encoder u_encoder")
        changed = changed.replace(".data(payload_in)", ".data((ce && we) ? payload_in : 64'b0)")
        changed = changed.replace("hsiao_secded_72_64_v2_algorithmic_decoder u_decoder",
                                  "p3_sram_decoder u_decoder")
        if changed == original or changed.count("p3_sram_") != 2:
            raise ValueError("Frozen SRAM22 wrapper does not match the expected adaptation points")
        wrapper_impl = directory / "rtl/p3_wrapper.sv"
        exact_write(wrapper_impl, (changed + """
module p3_sram_encoder(input [63:0] data, output [71:0] codeword);
  p3_parity parity(data, codeword[71:64]);
  assign codeword[63:0] = data;
endmodule

module p3_sram_decoder(input [71:0] word, output [63:0] data_out,
                       output correction_applied, output detected_uncorrectable);
  wire [7:0] syndrome;
  wire [2:0] flags;
  p3_syndrome check(word, syndrome);
  p3_correct locate(syndrome, word[63:0], data_out, flags);
  assign {correction_applied, detected_uncorrectable} = flags[1:0];
endmodule
""").encode("ascii"))
        # "matches" is an identifier in Verilog-2005 and a keyword in
        # SystemVerilog. The frozen mixed-language testbench uses the latter.
        core = emit(candidate)[0]
        if "syndrome_hits" in core:
            raise ValueError("An existing codec identifier conflicts with the SRAM port adapter")
        core = re.sub(r"\bmatches\b", "syndrome_hits", core)
        exact_write(directory / "rtl/codec.sv", core.encode("ascii"))
        config = config.replace(ORIGINAL_RTL[-1], "p3_wrapper.sv $(ATTEMPT07_DIR)/rtl/codec.sv")
    exact_write(directory / "config.mk", config.encode("ascii"))
    return directory, wrapper_impl


def verify_interface(root, directory, wrapper, candidate):
    outcome = directory.parent / "functional.json"
    if outcome.is_file():
        saved = read_json(outcome)
        if any(digest(directory.parent / name) != key for name, key in saved["artifact_sha256"].items()):
            raise ValueError("SRAM22 qualification receipt conflict")
        return saved
    ref_tb = directory.parent / "tb_attempt06_sram22.sv"
    exact_write(ref_tb, blob(f"{ATTEMPT6}/tests/{ref_tb.name}"))
    models = [directory / f"source_checkout/{macro}/{macro}.v" for macro in MACROS]
    paths = [*models, ref_tb, wrapper, *(directory / "rtl" / filename for filename in ORIGINAL_RTL[:-1])]
    if candidate is not None:
        paths.append(directory / "rtl/codec.sv")
    dependencies = frozen_dependencies(root)
    tools = guest_path(dependencies["sim"].parents[1])
    command = wsl("bash", guest_path(REPO / "research/phase2_plus/simulator/run_in.sh"),
                  guest_path(directory.parent))
    tool = command + [tools + "/bin/iverilog", "-B", tools + "/lib/ivl", "-g2012", "-s", "tb_attempt06_sram22",
                      "-o", "sram.vvp", *map(guest_path, paths)]
    compile_code = run_logged(tool, directory.parent / "compile.log", 50)
    sim_log = directory.parent / "sim.log"
    sim_code = (run_logged(command + [tools + "/bin/vvp", "sram.vvp"], sim_log, 60)
                if compile_code == 0 else None)
    accepted = sim_code == 0 and "HSIAO_SECDED_PASS singles=72 doubles=2556" in sim_log.read_text(encoding="ascii")
    result = {
        "evidence_class": "SRAM22_MODEL_RTL_FUNCTIONAL",
        "status": "PASS" if accepted else "FAIL", "useful_capacity_words": 256, "payload_bits": 64,
        "rtl_sha256": digest(wrapper), "compile_exit": compile_code, "simulation_exit": sim_code,
        "artifact_reference": outcome.relative_to(root).as_posix(),
        "artifact_sha256": {path.relative_to(directory.parent).as_posix(): digest(path) for path in
                            [*paths, *directory.parent.glob("*.log")]},
    }
    write_json(outcome, result)
    return result


def integrate(root, route):
    candidate = construct(minimum(64), "cse", "factored", development_batches())
    proof = qualify(candidate, root)
    if proof["status"] != "PASS":
        raise RuntimeError("Generated SRAM22 codec failed the standalone SAT or GF(2) proof")
    for label, codec in (("frozen-wrapper", None), ("same-code-write-isolated-v2", candidate)):
        directory, wrapper = stage(root, label, codec)
        functional = verify_interface(root, directory, wrapper, codec)
        print(f"SRAM22 {label}: {functional['status']} actual macro-model qualification", flush=True)
        if route and functional["status"] == "PASS":
            run_job(root, f"sram22-{label}-seed17", config="/rev2-repo/config.mk", source=directory,
                    seed=17, period=10, top="e0_sram22_top", mode="route", group="SRAM22_256x72",
                    qualification={
                        "status": "PASS", "candidate_id": ("sram22-" + candidate.identity if codec else "attempt07-e0"),
                        "code_id": candidate.code.code_id, "rtl_sha256": functional["rtl_sha256"],
                        "functional_artifact_reference": functional["artifact_reference"],
                        "rtl_core_proof": proof["artifact_reference"] if codec else None,
                    })


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    cli.add_argument("--route", action="store_true")
    args = cli.parse_args()
    root = args.raw.resolve()
    state(root)
    with worker_lock(root, "physical" if args.route else "sram22"):
        integrate(root, args.route)


if __name__ == "__main__":
    main()
