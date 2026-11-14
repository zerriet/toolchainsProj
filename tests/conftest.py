"""Small hand-built frames for testing the pipeline at its boundaries.

Reference times used throughout: a PIT departure scheduled at 10:00 local on
Wednesday 15 January 2025 (EST, UTC-5), so T = 15:00 UTC, the cutoff
C = 13:00 UTC (08:00 local) and the deadline D = C - 10 min = 12:50 UTC
(07:50 local).
"""

from datetime import UTC, date, datetime

import polars as pl
import pytest

from src.data_preparation.features import build_features
from src.data_preparation.preprocess import ASOSPreprocessor, BTSPreprocessor, RunwaysPreprocessor
from src.data_preparation.schema import ASOS_SCHEMA, BTS_SCHEMA, RUNWAY_SCHEMA

DAY = date(2025, 1, 15)


def hhmm_plus(hhmm: str, minutes: float) -> str:
    total = int(hhmm[:-2]) * 60 + int(hhmm[-2:]) + round(minutes)
    return f"{total // 60 % 24:02d}{total % 60:02d}"


def flight(
    *,
    origin: str = "PIT",
    dest: str = "JFK",
    dep: str = "1000",
    elapsed: float = 90.0,
    tail: str | None = "N1",
    number: str = "100",
    carrier: str = "AA",
    dep_delay: float | None = 0.0,
    cancelled: bool = False,
    diverted: bool = False,
    day: date = DAY,
    **overrides,
) -> dict:
    """One raw BTS row. Times are local HHMM; delays in minutes."""
    arr = hhmm_plus(dep, elapsed)
    operated = not cancelled and dep_delay is not None
    row = {
        "Year": float(day.year), "Month": float(day.month), "DayofMonth": float(day.day),
        "DayOfWeek": float(day.isoweekday()), "FlightDate": day,
        "Reporting_Airline": carrier, "Flight_Number_Reporting_Airline": number,
        "Tail_Number": tail, "Origin": origin, "Dest": dest,
        "CRSDepTime": dep, "CRSArrTime": arr,
        "DepTime": hhmm_plus(dep, dep_delay) if operated else None,
        "ArrTime": hhmm_plus(arr, dep_delay) if operated and not diverted else None,
        "CRSElapsedTime": elapsed,
        "ActualElapsedTime": elapsed if operated and not diverted else None,
        "AirTime": None, "TaxiOut": None, "WheelsOff": None, "WheelsOn": None, "TaxiIn": None,
        "DepDelay": dep_delay if operated else None,
        "DepDel15": float(dep_delay >= 15) if operated else None,
        "ArrDelay": dep_delay if operated and not diverted else None,
        "CarrierDelay": None, "WeatherDelay": None, "NASDelay": None,
        "SecurityDelay": None, "LateAircraftDelay": None,
        "Distance": 300.0,
        "Cancelled": float(cancelled), "CancellationCode": "B" if cancelled else None,
        "Diverted": float(diverted),
    }
    row.update(overrides)
    return row


def bts_frame(*rows: dict) -> pl.DataFrame:
    schema = {name: column.dtype.type for name, column in BTS_SCHEMA.columns.items()}
    return pl.DataFrame(list(rows), schema=schema, orient="row")


def utc(hour: int, minute: int = 0, day: date = DAY) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def report(valid: datetime, **overrides) -> dict:
    """One raw ASOS report at PIT."""
    row = {
        "station": "PIT", "valid": valid, "tmpf": 30.0, "dwpf": 20.0, "drct": 280.0,
        "sknt": 8.0, "gust": None, "vsby": 10.0, "wxcodes": None, "p01i": "0.00",
        "skyc1": "FEW", "skyl1": 3000.0, "skyc2": None, "skyl2": None,
        "skyc3": None, "skyl3": None, "skyc4": None, "skyl4": None,
    }
    row.update(overrides)
    return row


def asos_frame(*rows: dict) -> pl.DataFrame:
    schema = {name: column.dtype.type for name, column in ASOS_SCHEMA.columns.items()}
    schema["valid"] = pl.Datetime("ms", "UTC")
    return pl.DataFrame(list(rows), schema=schema, orient="row")


def runways_frame() -> pl.DataFrame:
    """PIT's runways 10L/28R, 10C/28C, 10R/28L and 14/32, headings in degrees true."""
    rows = [
        ("KPIT", 0, "10L", "28R", 92.0, 272.0),
        ("KPIT", 0, "10C", "28C", 92.0, 272.0),
        ("KPIT", 0, "10R", "28L", 92.0, 272.0),
        ("KPIT", 0, "14", "32", 132.0, 312.0),
    ]
    schema = {name: column.dtype.type for name, column in RUNWAY_SCHEMA.columns.items()}
    return pl.DataFrame(rows, schema=schema, orient="row")


@pytest.fixture
def build(tmp_path):
    """Run preprocessing and feature building on hand-built raw frames.

    Returns every scheduled departure from PIT (cancelled ones included), with
    the ASOS preprocessor available as build.asos for quarantine checks.
    """

    def run(flights: list[dict], reports: list[dict] | None = None) -> pl.DataFrame:
        legs = BTSPreprocessor().transform(bts_frame(*flights)).collect()
        reports = reports if reports is not None else [report(utc(12, 0))]
        run.asos = ASOSPreprocessor(quarantine_path=tmp_path / "quarantine.parquet")
        weather = run.asos.transform(asos_frame(*reports)).collect()
        runways = RunwaysPreprocessor().transform(runways_frame()).collect()
        return build_features(legs, weather, runways)

    return run


def one(frame: pl.DataFrame, **match) -> dict:
    """The single row matching the given column values, as a dict."""
    rows = frame.filter(**match)
    assert rows.height == 1, f"expected one row for {match}, found {rows.height}"
    return rows.row(0, named=True)
