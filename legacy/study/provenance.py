"""Small, inspectable records of the inputs and code behind an artifact."""
import hashlib
import json
import sys
from importlib.metadata import PackageNotFoundError, version
import subprocess
from datetime import UTC, datetime
from pathlib import Path

_SOURCE_ROOT = Path(__file__).resolve().parents[2]
ROOT = _SOURCE_ROOT if (_SOURCE_ROOT / "src" / "flightdelaypredictor").is_dir() else Path.cwd()
STUDY = ROOT / "data" / "study"
RESULTS = ROOT / "results" / "study"


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def code_state() -> dict:
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL)
    try:
        commit = git("rev-parse", "HEAD").decode().strip()
        dirty = bool(git("status", "--porcelain"))
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = "unavailable", None
    # Include untracked source too: a commit alone cannot identify work in progress.
    paths = sorted(Path(__file__).resolve().parents[1].rglob("*.py")) + [ROOT / "pyproject.toml", ROOT / "uv.lock"]
    packages = ["polars", "duckdb", "airportsdata", "pandera", "scikit-learn", "pandas", "pyarrow", "mlflow", "matplotlib"]
    installed = {}
    for package in packages:
        try:
            installed[package] = version(package)
        except PackageNotFoundError:
            installed[package] = "unavailable"
    paths += [Path(__file__).with_name("source_SHA256SUMS")]
    return {"commit": commit, "dirty": dirty, "python": sys.version, "platform": sys.platform,
            "installed_versions": installed,
            "source_sha256": {(str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)): sha256(p) for p in paths if p.is_file()}}


def write_manifest(path: Path, inputs: list[Path], config: dict, outputs=()) -> dict:
    record = {"created_utc": datetime.now(UTC).isoformat(), "code": code_state(),
              "adapted_from": "zerriet/toolchainsProj feature/full-pipeline-models@c5a8872",
              "config": config,
              "inputs": {str(p.resolve()): sha256(p) for p in inputs},
              "outputs": {str(p.resolve()): sha256(p) for p in outputs}}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    temporary.replace(path)
    return record


def write_parquet(frame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".parquet.part")
    frame.write_parquet(temporary, compression="snappy")
    temporary.replace(path)
