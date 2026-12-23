#!/usr/bin/env python3
"""Replay an opt-in Lean coverage expansion from the published full snapshot."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-12-10"
ARCHIVE_SHA256 = "cafcff88c11b32a67fedbfe4808d53aceed0a5d6909dcfb17de25f3a20048dd4"
ADDED = frozenset({"pt/dec-lei/18/2008", "pt/lei/150/1999"})
OWNER_FIELD = {
    "instrument": "id",
    "provision": "instrument_id",
    "extraction_issue": "instrument_id",
    "amendment": "provision_id",
}


def select_rows(rows, field: str, selected: frozenset[str]):
    """Preserve each selected JSONL row verbatim, including order and text."""
    for line in rows:
        key = json.loads(line)[field]
        if field == "provision_id":
            key = key.split("#", 1)[0]
        if key in selected:
            yield line


def verify_archive(path: Path) -> None:
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if digest != ARCHIVE_SHA256:
        raise ValueError(f"{path}: does not match the published {AS_OF} archive checksum")


def overlay(archive: Path, baseline: Path, output: Path) -> None:
    metadata = json.loads((baseline / "MANIFEST.json").read_text(encoding="utf-8"))
    if metadata["as_of"] != AS_OF:
        raise ValueError("the baseline and release must use the same snapshot date")
    output.mkdir()
    with tarfile.open(archive, "r:") as tar:
        for name, info in metadata["files"].items():
            table = name.split(".", 1)[0]
            compressed = baseline / name
            original = gzip.decompress(compressed.read_bytes())
            if hashlib.sha256(original).hexdigest() != info["sha256_of_content"]:
                raise ValueError(f"{compressed}: baseline hash mismatch")
            if table not in OWNER_FIELD:
                shutil.copyfile(compressed, output / name)
                continue
            if table == "instrument" and any(select_rows(original.splitlines(keepends=True), "id", ADDED)):
                raise ValueError("a selected instrument already exists in the baseline")
            entry = tar.getmember(f"snapshots/{AS_OF}/{name}")
            if not entry.isfile():
                raise ValueError(f"{entry.name}: expected a regular file")
            # Open only the selected table members; never extract archive paths.
            with tar.extractfile(entry) as raw, gzip.GzipFile(fileobj=raw) as release:
                addition = b"".join(select_rows(release, OWNER_FIELD[table], ADDED))
            if table == "instrument":
                rows = [json.loads(line) for line in addition.split(b"\n") if line]
                if len(rows) != len(ADDED) or {row["id"] for row in rows} != ADDED:
                    raise ValueError("the release does not contain exactly the requested instruments")
                if any(row["as_of"] != AS_OF for row in rows):
                    raise ValueError("a selected instrument came from a different snapshot date")
            combined = original + addition
            (output / name).write_bytes(gzip.compress(combined, mtime=0))
            metadata["files"][name] = {
                "rows": combined.count(b"\n"),
                "bytes_of_content": len(combined),
                "sha256_of_content": hashlib.sha256(combined).hexdigest(),
            }
    (output / "MANIFEST.json").write_text(json.dumps(metadata, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def run(archive: Path, output: Path) -> None:
    verify_archive(archive)
    with tempfile.TemporaryDirectory(prefix="ptlaw-coverage-") as tmp:
        project = Path(tmp) / "project"
        project.mkdir()
        for directory in ("ptlaw", "schemas"):
            shutil.copytree(ROOT / directory, project / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("lean-toolchain", "lakefile.toml", "verification/PtLaw/Basic.lean", "scripts/check_lean.py"):
            target = project / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        snapshot = project / "snapshot"
        overlay(archive, ROOT / "datasets" / "snapshots" / AS_OF, snapshot)
        env = os.environ.copy()
        env["PTLAW_BUILD_DIR"] = str(project / "build")
        python = sys.executable
        for args in (
            ["-m", "ptlaw", "import", "--as-of", AS_OF, "--dir", str(snapshot)],
            ["-m", "ptlaw", "references"],
            ["-m", "ptlaw", "lean"],
            ["scripts/check_lean.py"],
        ):
            subprocess.run([python, *args], cwd=project, env=env, check=True)

        manifest = json.loads((project / "verification" / "manifest.json").read_text(encoding="utf-8"))
        audit = json.loads((project / "build" / "lean_check.json").read_text(encoding="utf-8"))
        covered = {
            row["id"] for row in manifest["instruments"].values()
            if row["provisions"] > 0 and row["references"] > 0
        }
        if not ADDED <= covered or not audit["ok"]:
            raise ValueError("the Lean audit did not cover the requested instruments")
        output.mkdir(parents=True)
        for name in ("manifest.json", "PtLaw.lean", "PtLaw"):
            source = project / "verification" / name
            if source.is_dir():
                shutil.copytree(source, output / name)
            else:
                shutil.copyfile(source, output / name)
        shutil.copyfile(project / "build" / "lean_check.json", output / "lean_check.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="published snapshot-2026-12-10.tar")
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "extended-coverage",
                        help="new directory for kernel-checked Lean artifacts")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("--out must not already exist")
    try:
        run(args.archive, args.out)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
