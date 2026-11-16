"""Validate the raw data and build the time-sorted PIT departure feature table.

Writes data/processed/pit_departures.parquet (one row per operated departure),
row_counts.csv (rows after every step) and manifest.json (inputs, code state,
settings). The table is not split: the modelling side builds rolling monthly
folds from it.
"""

import argparse
import re
import sys
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import polars as pl
import pyarrow.parquet as pq

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data_preparation.features import build_features
from src.data_preparation.preprocess import (
    STATION_TO_AIRPORT, ASOSPreprocessor, BTSPreprocessor, RunwaysPreprocessor,
)
from src.data_preparation.provenance import RowCounts, write_manifest
from src.data_preparation.schema import features_schema
from src.data_preparation.table import check_weather_coverage, model_ready, select_targets
from src.data_preparation.validated_raw import (
    bts_file_month, bts_files, load_asos, load_bts, load_runways,
)
from src.utils.cli import require, run
from src.utils.constants import (
    ASOS_DATA_PATH, FEATURES_PATH, INBOUND_MAX_GAP, MANIFEST_PATH, PREDICTION_HORIZON,
    REALTIME_LAG, ROW_COUNTS_PATH, RUNWAYS_PATH, TARGET_AIRPORTS, WEATHER_MAX_AGE,
)


@dataclass(frozen=True)
class Settings:
    start: str
    end: str
    airports: tuple[str, ...]
    prediction_horizon_minutes: float = PREDICTION_HORIZON.total_seconds() / 60
    realtime_lag_minutes_assumed: float = REALTIME_LAG.total_seconds() / 60
    weather_max_age_minutes_assumed: float = WEATHER_MAX_AGE.total_seconds() / 60
    inbound_max_gap_hours: float = INBOUND_MAX_GAP.total_seconds() / 3600
    inbound_uses_final_tail_assignment: bool = True
    weather_conflicts: str = "quarantine every report at a conflicting station-minute"
    boundary: str = "no history before the first month; first-day features may be incomplete"


def parse_month(value: str) -> date:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        try:
            return date.fromisoformat(f"{value}-01")
        except ValueError:
            pass
    raise argparse.ArgumentTypeError("expected a valid month in YYYY-MM format")


def write_parquet(frame: pl.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory) / path.name
        frame.write_parquet(staged)
        staged.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=parse_month, default="2023-01", metavar="YYYY-MM")
    parser.add_argument("--end", type=parse_month, default="2026-08", metavar="YYYY-MM")
    args = parser.parse_args(argv)
    if args.start > args.end:
        parser.error("--start must be on or before --end")

    settings = Settings(start=f"{args.start:%Y-%m}", end=f"{args.end:%Y-%m}", airports=TARGET_AIRPORTS)
    airports = settings.airports
    counts = RowCounts()

    paths = bts_files(start=args.start, end=args.end)
    found = sorted(bts_file_month(path) for path in paths)
    counts.log("BTS monthly files", len(paths), f"{found[0]:%Y-%m} to {found[-1]:%Y-%m}")
    counts.log("BTS nationwide rows", sum(pq.read_metadata(path).num_rows for path in paths))
    raw_flights = load_bts(paths, airports=airports)
    counts.log("BTS rows touching target airports, after validation", raw_flights.height)

    legs = BTSPreprocessor(airports).run(raw_flights)
    counts.log("Flight legs (feature inputs, cancelled/diverted kept)", legs.height)
    counts.log("  cancelled legs", legs["Cancelled"].sum())
    counts.log("  diverted legs", legs["Diverted"].sum())
    counts.log("  scheduled arrivals inconsistent with elapsed time (set null)",
               legs["inconsistent_scheduled_arrival"].sum())
    counts.log("  legs without a UTC scheduled departure (DST gap/overlap)",
               legs["UTC_CRSDepTime"].null_count())

    stations = sorted(station for station, airport in STATION_TO_AIRPORT.items() if airport in airports)
    years = range(args.start.year, args.end.year + 1)
    raw_weather = load_asos(stations=stations, years=years)
    counts.log("ASOS reports after validation", raw_weather.height)
    asos = ASOSPreprocessor(airports)
    weather = asos.run(raw_weather)
    counts.log("  reports quarantined (conflicting station-minute)", asos.quarantined_rows,
               str(asos.quarantine_path) if asos.quarantined_rows else "")
    counts.log("ASOS reports used", weather.height)

    require(RUNWAYS_PATH, "run scripts/01_download.py --source runways")
    runways = RunwaysPreprocessor().run(load_runways())

    departures = build_features(legs, weather, runways, airports=airports)
    counts.log("Scheduled departures from target airports", departures.height)
    counts.log("  cancelled departures (not targets; counted in features)", departures["Cancelled"].sum())
    targets = select_targets(departures)
    counts.log("Operated departures (targets, diverted included)", targets.height)
    counts.log("  targets with an inbound leg", targets["has_inbound"].sum())
    counts.log("  targets with a usable weather report", targets["wx_valid_utc"].is_not_null().sum())
    check_weather_coverage(targets)
    counts.log("  targets flagged as suspected tail swaps", targets["tail_swap_suspected"].sum())

    table = model_ready(targets)
    features_schema(airports).validate(table, lazy=True)
    write_parquet(table, FEATURES_PATH)
    counts.log("Rows written", table.height, str(FEATURES_PATH))
    counts.write_csv(ROW_COUNTS_PATH)

    weather_inputs = sorted(
        path for station in stations for path in (ASOS_DATA_PATH / station).glob("*.parquet")
        if any(path.stem.endswith(str(year)) for year in years)
    )
    write_manifest(
        MANIFEST_PATH,
        inputs=[*paths, *weather_inputs, RUNWAYS_PATH],
        outputs=[FEATURES_PATH, ROW_COUNTS_PATH],
        settings=asdict(settings),
        row_counts=counts,
    )
    print(f"Wrote {table.height:,} rows x {table.width} columns to {FEATURES_PATH}")
    return 0


if __name__ == "__main__":
    run(main)
