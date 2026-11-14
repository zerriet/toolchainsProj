"""Download BTS flights, ASOS weather, and OurAirports runways."""

import argparse
import re
import sys
from datetime import date
from pathlib import Path

# Add the repository root to the import path when invoked as a script.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.downloader import ASOSDownloader, BTSDownloader, Downloader, RunwaysDownloader
from src.utils.constants import TARGET_AIRPORTS
from src.utils.station_codes import US_STATION_CODES

def parse_month(value: str) -> date:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        try:
            return date.fromisoformat(f"{value}-01")
        except ValueError:
            pass
    raise argparse.ArgumentTypeError("expected a valid month in YYYY-MM format")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("all", "bts", "weather", "runways"), default="all")
    parser.add_argument(
        "--start", type=parse_month, default="2023-01", metavar="YYYY-MM",
        help="first month, inclusive (default: %(default)s)",
    )
    parser.add_argument(
        "--end", type=parse_month, default="2026-08", metavar="YYYY-MM",
        help="last month, inclusive (default: %(default)s)",
    )
    parser.add_argument(
        "--location",
        help="IEM station code, e.g. PIT or KPIT, or 'all' for every station in US_STATION_CODES "
             f"(default: the target airports, {', '.join(TARGET_AIRPORTS)})",
    )
    parser.add_argument("--workers", type=int, default=6, help="BTS download threads (default: 6)")
    args = parser.parse_args(argv)

    if args.start > args.end:
        parser.error("--start must be on or before --end")
    if args.end.year > 2030:
        parser.error("--end year must be 2030 or earlier")
    if args.workers < 1:
        parser.error("--workers must be positive")
    stations = TARGET_AIRPORTS
    if args.location is not None and args.location.strip().lower() == "all":
        stations = None
    elif args.location is not None:
        station = args.location.strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{3,4}", station):
            parser.error("--location must be a three- or four-character station code")
        if len(station) == 4 and station.startswith("K") and station not in US_STATION_CODES:
            station = station[1:]
        stations = (station,)

    sources: list[Downloader] = []
    if args.source in ("all", "bts"):
        sources.append(BTSDownloader(workers=args.workers))
    if args.source in ("all", "weather"):
        sources.append(ASOSDownloader(stations, workers=args.workers))
    if args.source in ("all", "runways"):
        sources.append(RunwaysDownloader())

    succeeded = True
    try:
        for source in sources:
            succeeded = source.run(args.start, args.end) and succeeded
    except KeyboardInterrupt:
        return 130
    return int(not succeeded)


if __name__ == "__main__":
    sys.exit(main())
