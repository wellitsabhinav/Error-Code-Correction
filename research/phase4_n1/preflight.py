"""Initialize the Phase IV-N1 budget and locate the exact Phase III controls."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(REPO), str(HERE.parent / "phase3")]

from common import digest, read_json

CAMPAIGN = REPO / "campaigns/phase4_codeword_isolation_r1"
CONTRACT_FILE = CAMPAIGN / "contract.json"
CONTRACT = read_json(CONTRACT_FILE)
PHYSICAL = CONTRACT["physical"]
RAW = Path(CONTRACT["raw_root"] if sys.platform == "win32" else
           "/mnt/g/GREEN-ECC-PHY/experiments/phase4_n1")
PARENT = RAW.parent / "phase3"
SCREEN_RAW = RAW / "screen-v2"
PREFLIGHT_UTC = "2026-11-29T09:09:34.762301+00:00"
PREFLIGHT_FREE_BYTES = 76390699008


def check_campaign(*, initialize=False, require_time=True):
    path = RAW / "campaign.json"
    if initialize and not path.exists():
        started = datetime.fromisoformat(PREFLIGHT_UTC)
        deadline = started + timedelta(seconds=CONTRACT["budget"]["wall_seconds"])
        if datetime.now(timezone.utc) >= deadline:
            raise ValueError("The original campaign budget has elapsed")
        RAW.mkdir(parents=True, exist_ok=True)
        record = {
            "campaign_id": CONTRACT["campaign_id"],
            "contract_sha256": digest(CONTRACT_FILE),
            "parent_commit": CONTRACT["parent_commit"],
            "started_utc": PREFLIGHT_UTC,
            "deadline_utc": deadline.isoformat(),
            "initial_raw_drive_free_bytes": PREFLIGHT_FREE_BYTES,
            "init_raw_drive_free_bytes": shutil.disk_usage(RAW).free,
        }
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write("\n")
    record = read_json(path)
    if record["contract_sha256"] != digest(CONTRACT_FILE):
        raise ValueError("Phase IV contract bytes changed after initialization")
    if require_time and datetime.now(timezone.utc) >= datetime.fromisoformat(record["deadline_utc"]):
        raise ValueError("The original campaign budget has elapsed")
    if require_time:
        retained_bytes = sum(item.stat().st_size for item in RAW.rglob("*") if item.is_file())
        if retained_bytes >= CONTRACT["budget"]["additional_persistent_bytes"]:
            raise ValueError("Phase IV raw-storage budget exhausted")
    return record


def verified(path, sha256):
    if digest(path) != sha256:
        raise ValueError(f"Frozen artifact does not match its receipt: {path}")
    return path


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--init"]):
        raise SystemExit("usage: preflight.py [--init]")
    print(json.dumps(check_campaign(initialize="--init" in sys.argv), indent=2))
