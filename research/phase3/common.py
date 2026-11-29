"""Shared I/O and tool boundaries for the Phase III campaign."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

PACKAGE = Path(__file__).resolve().parent
REPO = PACKAGE.parents[1]
sys.path.insert(0, str(REPO))
CAMPAIGN = REPO / "campaigns/phase3_joint_optimization_r1"
CONTRACT_FILE = CAMPAIGN / "contract.json"
DEFAULT_RAW = Path("G:/GREEN-ECC-PHY/experiments/phase3" if os.name == "nt"
                   else "/mnt/g/GREEN-ECC-PHY/experiments/phase3")
CONTRACT = json.loads(CONTRACT_FILE.read_text(encoding="utf-8"))
PHYSICAL = CONTRACT["physical"]
BUDGET = CONTRACT["budget"]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n",
                    encoding="utf-8", newline="\n")
    temp.replace(path)


def utcnow():
    return datetime.now(timezone.utc)


def state(root, initialize=False):
    receipt = root / "campaign.json"
    if not receipt.exists() and initialize:
        start = utcnow()
        write_json(receipt, {
            "campaign_id": CONTRACT["campaign_id"], "parent_commit": CONTRACT["parent_commit"],
            "contract_sha256": digest(CONTRACT_FILE), "started_utc": start.isoformat(),
            "deadline_utc": (start + timedelta(seconds=BUDGET["wall_seconds"])).isoformat(),
            "initial_storage": storage(root),
        })
    record = read_json(receipt)
    if record["contract_sha256"] != digest(CONTRACT_FILE):
        raise ValueError("Campaign contract bytes changed after initialization")
    return record


def remaining(root):
    return (datetime.fromisoformat(state(root)["deadline_utc"]) - utcnow()).total_seconds()


def storage(root):
    retained = 0
    for root_name, _, names in os.walk(root):
        for name in names:
            try:
                retained += (Path(root_name) / name).stat().st_size
            except FileNotFoundError:
                continue
    return {
        "utc": utcnow().isoformat(), "retained_bytes": retained,
        "raw_drive_free_bytes": shutil.disk_usage(root).free,
        "checkout_drive_free_bytes": shutil.disk_usage(REPO).free,
    }


def storage_ok(sample):
    return (sample["retained_bytes"] < BUDGET["persistent_bytes"]
            and min(sample["raw_drive_free_bytes"], sample["checkout_drive_free_bytes"])
            >= BUDGET["minimum_free_bytes"])


@contextmanager
def worker_lock(root, name="physical"):
    root.mkdir(parents=True, exist_ok=True)
    with (root / f".{name}.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def wsl(*args):
    return ["wsl.exe", "-d", "AutonomousEDA", "--exec", *args] if os.name == "nt" else list(args)


def guest_path(path):
    resolved = path.resolve().as_posix()
    if os.name != "nt":
        return resolved
    drive, rest = resolved.split(":", 1)
    return f"/mnt/{drive.lower()}{rest}"


def container(name, seconds, script, mounts=(), args=()):
    volumes = [option for source, destination in mounts
               for option in ("--volume", f"{guest_path(source)}:{destination}")]
    return wsl(
        "docker", "run", "--pull", "never", "--rm", "--network", "none",
        "--platform", "linux/amd64", "--name", name, "--cpus", str(BUDGET["job_cores"]),
        "--memory", f"{BUDGET['job_memory_mib']}m", "--memory-swap", f"{BUDGET['job_memory_mib']}m",
        "--pids-limit", "256", "--tmpfs", "/tmp:rw,exec,nosuid,size=1g",
        *volumes, "--entrypoint", "/usr/bin/timeout", PHYSICAL["image"],
        "--kill-after=8s", f"{seconds}s", "/bin/bash", script, *args,
    )


def run_logged(argv, log, timeout, *, cwd=REPO):
    start = time.monotonic()
    code = None
    with log.open("wb") as stream:
        try:
            code = subprocess.run(argv, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT,
                                  timeout=timeout, check=False).returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            stream.write(f"\n{type(exc).__name__}: {exc}\n".encode())
    write_json(log.with_suffix(".command.json"), {"argv": list(map(str, argv)), "exit": code,
                                                   "seconds": time.monotonic() - start})
    return code
