#!/usr/bin/env python3
"""Export and verify separate ISCAS reproducer and campaign evidence ZIPs."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from reproduce_iscas import CAMPAIGN, PARENT, ROOT, digest


REPRODUCER_PATHS = (
    "scripts/reproduce_iscas.py",
    "experiments/iscas/generated",
    "LICENSE",
    "requirements.txt",
    "requirements-lock.txt",
)
EVIDENCE_PATHS = tuple(path.relative_to(ROOT).as_posix() for path in (PARENT, CAMPAIGN))


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def write_archive(path: Path, revision: str, inputs: tuple[str, ...], description: str) -> None:
    tree = git("ls-tree", "-rz", revision, "--", *inputs).decode("utf-8")
    with ZipFile(path, "x") as archive:
        archive.writestr(
            ZipInfo(f"{path.stem}.md"),
            f"# {description}\n\n"
            f"Source revision `{revision}` of GREENS.\n\n"
            "Extract the reproducer and evidence ZIPs into the same empty directory. "
            "Run `python scripts/reproduce_iscas.py --check` there with Python 3.10–3.12.\n",
        )
        for entry in tree.rstrip("\0").split("\0"):
            metadata, relative = entry.split("\t", 1)
            mode, kind, _ = metadata.split()
            if kind != "blob" or mode not in ("100644", "100755"):
                raise ValueError(f"Unsupported Git entry in the export: {relative}")
            info = ZipInfo(relative)
            info.create_system = 3  # Store the Git mode as Unix file permissions.
            info.external_attr = int(mode, 8) << 16
            info.compress_type = ZIP_DEFLATED
            # Use checkout bytes so that Git's mixed newline rules are preserved.
            with (ROOT / relative).open("rb") as source, archive.open(info, "w") as target:
                shutil.copyfileobj(source, target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "tmp/iscas-artifact",
        help="New directory for both ZIPs and their SHA256SUMS",
    )
    output = parser.parse_args().output.resolve()
    if output.exists():
        parser.error(f"Output directory already exists: {output}")

    try:
        revision = git("rev-parse", "HEAD").decode("ascii").strip()
        changes = subprocess.run(
            ["git", "diff", "--quiet", revision, "--", *REPRODUCER_PATHS, *EVIDENCE_PATHS],
            cwd=ROOT,
        )
        if changes.returncode == 1:
            raise ValueError("Export inputs differ from the recorded source revision")
        changes.check_returncode()

        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".iscas-export-", dir=output.parent) as temporary:
            bundle_dir = Path(temporary) / "bundles"
            bundle_dir.mkdir()
            reproducer = bundle_dir / "greens-iscas-reproducer.zip"
            evidence = bundle_dir / "greens-iscas-evidence.zip"
            write_archive(reproducer, revision, REPRODUCER_PATHS, "GREENS ISCAS reproducer")
            write_archive(evidence, revision, EVIDENCE_PATHS, "GREENS ISCAS campaign evidence")

            check_dir = Path(temporary) / "check"
            for archive_path in (reproducer, evidence):
                with ZipFile(archive_path) as archive:
                    archive.extractall(check_dir)
            subprocess.run(
                [sys.executable, "scripts/reproduce_iscas.py", "--check"], cwd=check_dir, check=True,
            )

            (bundle_dir / "SHA256SUMS").write_text(
                "".join(f"{digest(path)}  {path.name}\n" for path in (reproducer, evidence)),
                encoding="ascii", newline="\n",
            )
            bundle_dir.rename(output)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(f"Verified archives written to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
