"""Download raw data into data/raw/ and verify it against SHA256SUMS.

  uv run python scripts/download.py            # download missing files, verify
  uv run python scripts/download.py --write-sums   # (maintainers) record hashes

Raw files are never modified after download. BTS = On-Time Reporting
(Reporting Carrier), one ZIP per month. ASOS = KPIT reports from the Iowa
Environmental Mesonet, one CSV per year, timestamps in UTC.
"""

import argparse
import hashlib
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
SUMS = ROOT / "SHA256SUMS"
YEARS = [2023, 2024, 2025]

BTS_URL = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{y}_{m}.zip"
)
ASOS_VARS = ["tmpf", "dwpf", "sknt", "gust", "vsby", "skyc1", "skyl1", "wxcodes", "p01i"]
ASOS_URL = (
    "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?station=PIT"
    + "".join(f"&data={v}" for v in ASOS_VARS)
    + "&year1={y}&month1=1&day1=1&year2={y2}&month2=1&day2=1"
    "&tz=Etc/UTC&format=onlycomma&latlon=no&missing=M&trace=T&direct=no"
    "&report_type=3&report_type=4"
)


def targets():
    for y in YEARS:
        for m in range(1, 13):
            yield RAW / "bts" / f"bts_{y}_{m:02d}.zip", BTS_URL.format(y=y, m=m)
    for y in YEARS:
        yield RAW / "asos" / f"kpit_{y}.csv", ASOS_URL.format(y=y, y2=y + 1)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, dest: Path, tries: int = 4) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "cmu-06763-project"})
            with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            tmp.rename(dest)
            return
        except Exception as e:  # network hiccups: retry with backoff
            print(f"  retry {i + 1}/{tries} for {dest.name}: {e}")
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"failed to download {url}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-sums", action="store_true")
    args = ap.parse_args()

    for dest, url in targets():
        if not dest.exists():
            print(f"downloading {dest.relative_to(ROOT)}")
            fetch(url, dest)

    rel = {str(d.relative_to(ROOT)): d for d, _ in targets()}
    if args.write_sums:
        SUMS.write_text("".join(f"{sha256(p)}  {r}\n" for r, p in rel.items()))
        print(f"wrote {SUMS.name} ({len(rel)} files)")
        return

    if not SUMS.exists():
        sys.exit("SHA256SUMS missing; run with --write-sums once and commit it")
    expected = dict(line.split()[::-1] for line in SUMS.read_text().splitlines() if line)
    bad = [r for r, p in rel.items() if expected.get(r) != sha256(p)]
    if bad:
        sys.exit(f"checksum mismatch: {bad}")
    print(f"all {len(rel)} raw files match SHA256SUMS")


if __name__ == "__main__":
    main()
