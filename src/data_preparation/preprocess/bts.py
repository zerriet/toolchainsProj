"""Select BTS flights touching the target airports and normalize their times and types."""

from collections import defaultdict
from collections.abc import Collection

import airportsdata
import polars as pl

from src.utils.constants import TARGET_AIRPORTS

from .base import Preprocessor

# Match the ASOS observation timestamp type.
UTC_TIMESTAMP = pl.Datetime("ms", "UTC")
# airportsdata now lists Palm Beach under its new code, DJT. BTS still reports
# PBI for 2023-2025, so map it by hand instead of excluding those flights.
_MANUAL_TIME_ZONES = {"PBI": "America/New_York"}
_MINUTE_FIELDS = (
    "CRSElapsedTime", "ActualElapsedTime", "AirTime", "TaxiOut", "TaxiIn", "DepDelay", "ArrDelay",
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
)


def _group_time_zones(codes: pl.Series, airports: dict) -> dict[str, list[str]]:
    grouped = defaultdict(list)
    for code in codes.unique().drop_nulls():
        zone = airports.get(code, {}).get("tz") or _MANUAL_TIME_ZONES.get(code)
        if not zone:
            raise ValueError(f"No airport time zone for BTS code {code!r}")
        grouped[zone].append(code)
    return grouped


def _clock_offset(field: str) -> pl.Expr:
    hhmm = pl.col(field).cast(pl.Int32)
    return pl.duration(minutes=hhmm // 100 * 60 + hhmm % 100, time_unit="ms")


def _minutes(column: str | pl.Expr) -> pl.Expr:
    value = pl.col(column) if isinstance(column, str) else column
    return pl.duration(milliseconds=(value * 60_000).round().cast(pl.Int64), time_unit="ms")


def _utc_clock(
    field: str,
    airport_column: str,
    zones: dict[str, list[str]],
    expected: pl.Expr | None = None,
) -> pl.Expr:
    base_date = pl.col("FlightDate").cast(pl.Datetime("ms"))
    clocks = []
    for zone, codes in zones.items():
        local_clock = base_date + _clock_offset(field)
        if expected is not None:
            # Use elapsed time or delay to infer the local calendar day, while
            # keeping the published HHMM as the wall-clock reading.
            local_expected = expected.dt.convert_time_zone(zone).dt.replace_time_zone(None)
            days = ((local_expected - local_clock).dt.total_milliseconds() / 86_400_000).round()
            local_clock = local_clock + pl.duration(
                days=days.fill_null(0).cast(pl.Int64), time_unit="ms"
            )
        clocks.append(
            pl.when(pl.col(airport_column).is_in(codes))
            .then(local_clock)
            .otherwise(None)
            .dt.replace_time_zone(zone, ambiguous="null", non_existent="null")
            .dt.convert_time_zone("UTC")
        )
    return pl.coalesce(*clocks, pl.lit(None, dtype=UTC_TIMESTAMP)).alias(f"UTC_{field}")


class BTSPreprocessor(Preprocessor):
    """Keep every flight touching the target airports, including cancelled and
    diverted ones. Features count them as scheduled traffic or as inbound legs;
    the target population is selected later, after features are built.
    """

    filename = "bts_legs.parquet"

    def __init__(self, airports: Collection[str] = TARGET_AIRPORTS):
        self.airports = tuple(airports)

    def transform(self, flights: pl.DataFrame) -> pl.LazyFrame:
        flights = flights.filter(
            pl.col("Origin").is_in(self.airports) | pl.col("Dest").is_in(self.airports)
        )
        airports = airportsdata.load("IATA")
        origins = _group_time_zones(flights["Origin"], airports)
        destinations = _group_time_zones(flights["Dest"], airports)
        scheduled_dep = pl.col("UTC_CRSDepTime")
        scheduled_arr = pl.col("UTC_CRSArrTime")
        actual_dep = pl.col("UTC_DepTime")
        return (
            flights.lazy()
            .with_columns(
                pl.col("Year").cast(pl.Int16),
                pl.col("Month", "DayofMonth", "DayOfWeek").cast(pl.Int8),
                pl.col("Cancelled", "Diverted").cast(pl.Boolean),
                pl.col("DepDel15").cast(pl.Int8),
                _utc_clock("CRSDepTime", "Origin", origins),
            )
            .with_columns(
                _utc_clock(
                    "CRSArrTime", "Dest", destinations,
                    pl.coalesce(scheduled_dep + _minutes("CRSElapsedTime"), scheduled_dep),
                ),
                _utc_clock(
                    "DepTime", "Origin", origins,
                    pl.coalesce(scheduled_dep + _minutes("DepDelay"), scheduled_dep),
                ),
            )
            .with_columns(
                # The published arrival clock must agree with departure plus
                # scheduled elapsed time; if not, one of them is wrong. Keep
                # the flight, but its arrival cannot place an inbound leg.
                (
                    (scheduled_arr <= scheduled_dep)
                    | (scheduled_arr != scheduled_dep + _minutes("CRSElapsedTime"))
                ).fill_null(False).alias("inconsistent_scheduled_arrival"),
                # Actual times as schedule + delay in UTC, which avoids local
                # clock readings that do not exist on daylight-saving nights.
                # The clock reading is a fallback when the delay is missing.
                pl.coalesce(scheduled_dep + _minutes("DepDelay"), actual_dep).alias("UTC_DepTime"),
            )
            .with_columns(
                pl.when(~pl.col("inconsistent_scheduled_arrival")).then(scheduled_arr)
                .alias("UTC_CRSArrTime"),
                _utc_clock(
                    "ArrTime", "Dest", destinations,
                    pl.coalesce(
                        actual_dep + _minutes("ActualElapsedTime"),
                        scheduled_arr + _minutes("ArrDelay"),
                        scheduled_arr,
                    ),
                ),
            )
            .with_columns(
                pl.when(pl.col("ArrTime").is_not_null())
                .then(pl.coalesce(scheduled_arr + _minutes("ArrDelay"), pl.col("UTC_ArrTime")))
                .alias("UTC_ArrTime"),
                pl.col(*_MINUTE_FIELDS).cast(pl.Float64),
            )
        )
