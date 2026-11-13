"""Filter BTS flights and normalize their time fields."""

from collections import defaultdict

import airportsdata
import polars as pl

from .base import ALLOWED_AIRPORTS, Preprocessor

# Match the ASOS observation timestamp type.
UTC_TIMESTAMP = pl.Datetime("ms", "UTC")
_EXCLUDED_AIRPORTS = ("PBI", "DJT")
_MINUTE_FIELDS = (
    "ActualElapsedTime", "AirTime", "TaxiOut", "TaxiIn", "DepDelay", "ArrDelay",
)
_DELAY_CAUSE_FIELDS = (
    "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay",
)


def _group_time_zones(codes: pl.Series, airports: dict) -> dict[str, list[str]]:
    grouped = defaultdict(list)
    for code in codes.unique():
        zone = airports.get(code, {}).get("tz")
        if not zone:
            raise ValueError(f"No airport time zone for BTS code {code!r}")
        grouped[zone].append(code)
    return grouped


def _clock_offset(field: str) -> pl.Expr:
    hhmm = pl.col(field).cast(pl.Int32)
    return pl.duration(minutes=hhmm // 100 * 60 + hhmm % 100, time_unit="ms")


def _minute_duration(field: str) -> pl.Expr:
    return (pl.col(field) * 60_000).round().cast(pl.Duration("ms"))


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


def _eligible_flights(flights: pl.DataFrame) -> pl.DataFrame:
    return flights.filter(
        (pl.col("Cancelled") == 0)
        & (pl.col("Diverted") == 0)
        & ~pl.any_horizontal(pl.col("Origin", "Dest").is_in(_EXCLUDED_AIRPORTS))
        & (pl.col("Origin").is_in(ALLOWED_AIRPORTS) | pl.col("Dest").is_in(ALLOWED_AIRPORTS))
    )


class BTSPreprocessor(Preprocessor):
    filename = "bts.parquet"

    def scheduled_departures(self, flights: pl.DataFrame) -> pl.LazyFrame:
        """Filter eligible flights and normalize their scheduled departure times."""
        flights = _eligible_flights(flights)
        origins = _group_time_zones(flights["Origin"], airportsdata.load("IATA"))
        return flights.lazy().with_columns(_utc_clock("CRSDepTime", "Origin", origins))

    def transform(self, flights: pl.DataFrame) -> pl.LazyFrame:
        flights = _eligible_flights(flights)
        airports = airportsdata.load("IATA")
        origins = _group_time_zones(flights["Origin"], airports)
        destinations = _group_time_zones(flights["Dest"], airports)
        scheduled_dep = pl.col("UTC_CRSDepTime")
        scheduled_arr = pl.col("UTC_CRSArrTime")
        actual_dep = pl.col("UTC_DepTime")
        scheduled_elapsed = pl.col("UTC_CRSElapsedTime")
        return (
            flights.lazy()
            .with_columns(
                _utc_clock("CRSDepTime", "Origin", origins),
                _minute_duration("CRSElapsedTime").alias("UTC_CRSElapsedTime"),
                *(_minute_duration(field).alias(field) for field in _MINUTE_FIELDS),
                *(
                    _minute_duration(field).fill_null(pl.duration(milliseconds=0, time_unit="ms"))
                    .alias(field)
                    for field in _DELAY_CAUSE_FIELDS
                ),
                # BTS reports these as local clocks. Encode them as offsets from midnight.
                *(_clock_offset(field).alias(field) for field in ("WheelsOff", "WheelsOn")),
            )
            .with_columns(
                _utc_clock(
                    "CRSArrTime", "Dest", destinations,
                    pl.coalesce(scheduled_dep + scheduled_elapsed, scheduled_dep),
                ),
                _utc_clock(
                    "DepTime", "Origin", origins,
                    pl.coalesce(scheduled_dep + pl.col("DepDelay"), scheduled_dep),
                ),
            )
            .with_columns(
                _utc_clock(
                    "ArrTime", "Dest", destinations,
                    pl.coalesce(
                        actual_dep + pl.col("ActualElapsedTime"),
                        scheduled_arr + pl.col("ArrDelay"),
                        scheduled_arr,
                    ),
                ),
            )
            .drop("DepTime", "ArrTime", "CRSElapsedTime", "Cancelled", "Diverted", "CancellationCode")
        )
