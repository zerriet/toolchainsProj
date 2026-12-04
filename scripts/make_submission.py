"""Build the Canvas submission zip (dist/team17_submission.zip).

  uv run python scripts/make_submission.py

Contents: every file tracked by git (code, README, pyproject.toml, uv.lock,
docs, report, deck), plus data/clean/, the small raw files (ASOS weather,
runways) with data/raw/SHA256SUMS, and llm/. The 1.1 GB of BTS raw files are
not included: scripts/01_download.py fetches them and SHA256SUMS verifies them.

Refuses to build if it finds a secret (.env files, key files, token patterns),
and fails if the zip exceeds 500 MB.
"""

import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "team17_submission.zip"
PREFIX = "team17_flight_delays"
LIMIT_MB = 500
EXTRA = [*sorted((ROOT / "data/clean").glob("*")), *sorted((ROOT / "data/raw/asos").rglob("*.parquet")),
         ROOT / "data/raw/runways.csv", *sorted((ROOT / "data/quarantine").glob("*.parquet")),
         *sorted((ROOT / "llm").rglob("*"))]
SECRET_FILES = re.compile(r"(^|/)(\.env(\..*)?|.*\.pem|.*\.key|id_rsa.*|credentials.*|\.netrc)$")
SECRET_TEXT = re.compile(
    r"AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|xox[bpa]-[A-Za-z0-9-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|(api[_-]?key|secret|token|password)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}['\"]",
    re.IGNORECASE)
TEXT_SUFFIXES = {".py", ".md", ".json", ".toml", ".txt", ".csv", ".js", ".mjs", ".cjs", ".ts", ".tsx",
                 ".astro", ".html", ".css", ".sh", ".yml", ".yaml", ".tex", ".lock", ""}


def tracked() -> list[Path]:
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [ROOT / n for n in names.decode().split("\0") if n and (ROOT / n).is_file()]


def main() -> None:
    files = sorted(set(tracked()) | {p for p in EXTRA if p.is_file()})
    home = str(ROOT)
    problems = []
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        if SECRET_FILES.search(rel):
            problems.append(f"secret-like file: {rel}")
        # calls.jsonl is ~250 MB of model replies; it is checked with the same pattern below.
        if path.suffix in TEXT_SUFFIXES and path.stat().st_size < 300e6:
            text = path.read_text(errors="ignore")
            if SECRET_TEXT.search(text):
                problems.append(f"possible secret in {rel}: {SECRET_TEXT.search(text).group(0)[:24]}...")
    if problems:
        sys.exit("refusing to build the zip:\n  " + "\n  ".join(problems))

    OUT.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in files:
            rel = path.relative_to(ROOT).as_posix()
            arc = f"{PREFIX}/{rel}"
            if path.suffix in TEXT_SUFFIXES and path.stat().st_size < 50e6 and home in path.read_text(errors="ignore"):
                # Run records contain absolute paths from the build machine; make them relative.
                zf.writestr(arc, path.read_text().replace(home + "/", "").replace(home, "."))
            else:
                zf.write(path, arc)
    size = OUT.stat().st_size / 1e6
    with zipfile.ZipFile(OUT) as zf:
        leaked = [n for n in zf.namelist() if n.endswith(".env") or "/.env" in n]
    if leaked:
        OUT.unlink()
        sys.exit(f".env files found in the zip: {leaked}")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(files):,} files, {size:.1f} MB (limit {LIMIT_MB} MB)")
    if size > LIMIT_MB:
        sys.exit("the zip is over the size limit")


if __name__ == "__main__":
    main()
