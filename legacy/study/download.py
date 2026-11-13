"""Verified BTS cache reuse and versioned, four-layer KPIT weather acquisition.

Adapted from the teammate's scripts/download.py at c5a8872.
"""
import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from flightdelaypredictor.loadData import download_flight_month, flight_months
from .provenance import ROOT, sha256, write_manifest

WEATHER = ROOT / "data" / "weather"
ASOS_VARS = ["tmpf", "dwpf", "sknt", "gust", "vsby", "wxcodes", "p01i"] + [
    f"sky{kind}{layer}" for layer in range(1, 5) for kind in ("c", "l")
]


def bts_hashes() -> dict[tuple[int, int], str]:
    """Teammate's recorded snapshot, not a BTS-published authenticity guarantee."""
    sums = Path(__file__).with_name("source_SHA256SUMS")
    out = {}
    for line in sums.read_text().splitlines():
        digest, name = line.split()
        if "/bts/" in name:
            _, year, month = Path(name).stem.split("_")
            out[int(year), int(month)] = digest
    return out


def verified_flight_month(year: int, month: int, directory=ROOT / "data" / "flights") -> Path:
    expected = bts_hashes().get((year, month))
    if expected is None:
        raise ValueError(f"No recorded BTS checksum for {year}-{month:02d}")
    return download_flight_month(year, month, directory, expected_sha256=expected)


def weather_url(year: int) -> str:
    params = [("station", "PIT"), *[("data", name) for name in ASOS_VARS],
              ("year1", year), ("month1", 1), ("day1", 1),
              ("year2", year + 1), ("month2", 1), ("day2", 1),
              ("tz", "Etc/UTC"), ("format", "onlycomma"), ("latlon", "no"),
              ("missing", "M"), ("trace", "T"), ("direct", "no"),
              ("report_type", 3), ("report_type", 4)]
    return "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?" + urllib.parse.urlencode(params)


def weather_path(year: int, directory=WEATHER) -> Path:
    # Old skyc1-only archives and their hashes must never masquerade as this request.
    return directory / f"kpit_{year}_layers4_v1.csv"


def verify_weather(year: int, directory=WEATHER) -> Path:
    path = weather_path(year, directory)
    record = json.loads(path.with_suffix(".json").read_text())
    if record["config"]["url"] != weather_url(year):
        raise ValueError(f"Weather request identity mismatch: {path}")
    if record["outputs"].get(str(path.resolve())) != sha256(path):
        raise ValueError(f"Weather checksum mismatch: {path}")
    return path


def fetch_weather(year: int, directory=WEATHER, tries=4) -> Path:
    path = weather_path(year, directory)
    if path.exists():
        return verify_weather(year, directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".csv.part")
    url = weather_url(year)
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "flightdelaypredictor-course-study"})
            with urllib.request.urlopen(request, timeout=300) as response, temp.open("wb") as target:
                while chunk := response.read(1 << 20):
                    target.write(chunk)
            # Detect HTML error pages before treating the acquisition as successful.
            from .pipeline import normalize_weather
            import polars as pl
            conflicts = path.with_suffix(".conflicts.csv")
            frame = normalize_weather(pl.read_csv(temp, infer_schema=False), conflict_report=conflicts)
            if frame.is_empty() or set(frame["wx_time"].dt.year().to_list()) != {year}:
                raise ValueError(f"Weather response is empty or outside requested year {year}")
            temp.replace(path)
            write_manifest(path.with_suffix(".json"), [], {"url": url, "year": year,
                           "hash_kind": "locally recorded acquisition; not upstream checksum",
                           "timestamp_conflicts": "quarantine all conflicting reports"}, [path, conflicts])
            return path
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("No download attempt completed")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-year", type=int, default=2023)
    parser.add_argument("--end-year", type=int, default=2025)
    parser.add_argument("--month", type=int)
    parser.add_argument("--weather-only", action="store_true")
    args = parser.parse_args(argv)
    months = flight_months(args.start_year, args.end_year, args.month)
    if not args.weather_only:
        for year, month in months:
            verified_flight_month(year, month)
    for year in sorted({year for year, _ in months}):
        print(fetch_weather(year))


if __name__ == "__main__":
    main()
