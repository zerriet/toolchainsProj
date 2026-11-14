"""Row counts and a manifest recording the inputs, code and settings behind a build.

Adapted from legacy/study/provenance.py. Modelling runs can log the manifest
to MLflow so each result names the exact data it was trained on.
"""

import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import polars as pl
from tqdm import tqdm

from src.utils.constants import PROJECT_ROOT

_PACKAGES = ("polars", "duckdb", "pandera", "pyarrow", "airportsdata")


class RowCounts:
    """Log the row count after every pipeline step, in order."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def log(self, step: str, rows: int, note: str = "") -> None:
        self.rows.append({"step": step, "rows": rows, "note": note})
        tqdm.write(f"{step:<62} {rows:>10,}  {note}")

    def write_csv(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(self.rows, schema={"step": pl.String, "rows": pl.Int64, "note": pl.String}).write_csv(path)


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _relative(path: Path) -> str:
    path = path.resolve()
    return str(path.relative_to(PROJECT_ROOT)) if path.is_relative_to(PROJECT_ROOT) else str(path)


def code_state() -> dict:
    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=PROJECT_ROOT, stderr=subprocess.DEVNULL).decode()

    try:
        commit = git("rev-parse", "HEAD").strip()
        dirty = bool(git("status", "--porcelain", "--untracked-files=no", "--", "src", "scripts").strip())
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = "unavailable", None
    installed = {}
    for package in _PACKAGES:
        try:
            installed[package] = version(package)
        except PackageNotFoundError:
            installed[package] = "unavailable"
    return {"commit": commit, "uncommitted_source_changes": dirty, "python": sys.version.split()[0],
            "packages": installed}


def write_manifest(
    path: Path, *, inputs: list[Path], outputs: list[Path], settings: dict, row_counts: RowCounts,
) -> dict:
    record = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "code": code_state(),
        "settings": settings,
        "row_counts": row_counts.rows,
        "inputs_sha256": {_relative(p): sha256(p) for p in inputs},
        "outputs_sha256": {_relative(p): sha256(p) for p in outputs},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_suffix(path.suffix + ".part")
    staged.write_text(json.dumps(record, indent=2, default=str) + "\n")
    staged.replace(path)
    return record
