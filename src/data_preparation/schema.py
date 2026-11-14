"""Pandera schemas for the raw inputs and for the published feature table."""

from collections.abc import Collection
from datetime import timedelta

import pandera.polars as pa
import polars as pl

from src.utils.constants import (
    ASOS_COLUMNS, BTS_COLUMNS, FEATURE_TIERS, INBOUND_STATUSES, LATE_THRESHOLD_MINUTES, LEAKY_COLUMNS,
    PREDICTION_HORIZON, REALTIME_LAG, RUNWAY_COLUMNS, SCHEDULED_DEPARTURE, TARGET,
    TARGET_AIRPORTS, WEATHER_MAX_AGE,
)


def _finite(data: pa.PolarsData) -> pl.LazyFrame:
    return data.lazyframe.select(pl.col(data.key).is_finite())


def _amount(data: pa.PolarsData) -> pl.LazyFrame:
    value = pl.col(data.key)
    number = value.cast(pl.Float64, strict=False)
    return data.lazyframe.select(
        (value == "T") | (number.is_finite() & (number >= 0)).fill_null(False)
    )


def _number(*checks: pa.Check, nullable: bool = True) -> pa.Column:
    return pa.Column(pl.Float64, [pa.Check(_finite), *checks], nullable=nullable)


def _clock(nullable: bool = False) -> pa.Column:
    return pa.Column(
        pl.String,
        pa.Check.str_matches(r"^(?:2400|(?:[01]?[0-9]|2[0-3])?[0-5][0-9]|[0-9])$"),
        nullable=nullable,
    )


def _date_parts_match(data: pa.PolarsData) -> pl.LazyFrame:
    date = pl.col("FlightDate")
    return data.lazyframe.select(
        (pl.col("Year") == date.dt.year())
        & (pl.col("Month") == date.dt.month())
        & (pl.col("DayofMonth") == date.dt.day())
        & (pl.col("DayOfWeek") == date.dt.weekday())
    )


_bts_columns = {
    **{name: _number() for name in (
        "CRSElapsedTime", "ActualElapsedTime", "AirTime", "TaxiOut", "TaxiIn",
        "DepDelay", "ArrDelay", "CarrierDelay", "WeatherDelay", "NASDelay",
        "SecurityDelay", "LateAircraftDelay", "Distance",
    )},
    "DepDel15": _number(pa.Check.isin([0.0, 1.0])),
    **{name: _clock() for name in ("CRSDepTime", "CRSArrTime")},
    **{name: _clock(nullable=True) for name in ("DepTime", "ArrTime", "WheelsOff", "WheelsOn")},
    **{name: _number(pa.Check.isin([0.0, 1.0]), nullable=False)
       for name in ("Cancelled", "Diverted")},
    **{name: pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z]{3}$"))
       for name in ("Origin", "Dest")},
    **{name: _number(nullable=False) for name in ("Year", "Month", "DayofMonth", "DayOfWeek")},
    "FlightDate": pa.Column(pl.Date),
    "Reporting_Airline": pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z0-9]{2,}$")),
    "Flight_Number_Reporting_Airline": pa.Column(pl.String, pa.Check.str_matches(r"^[0-9]+$")),
    "Tail_Number": pa.Column(pl.String, nullable=True),
    "CancellationCode": pa.Column(pl.String, pa.Check.isin(["A", "B", "C", "D"]), nullable=True),
}

BTS_SCHEMA = pa.DataFrameSchema(
    {name: _bts_columns[name] for name in BTS_COLUMNS},
    checks=pa.Check(_date_parts_match, name="flight_date_matches_calendar_fields"),
    strict=True,
)


_asos_columns = {
    "station": pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z0-9]+$")),
    "valid": pa.Column(pl.Datetime("ms", "UTC")),
    "tmpf": _number(),
    "dwpf": _number(),
    "drct": _number(pa.Check.in_range(0, 360)),
    **{name: _number(pa.Check.ge(0)) for name in (
        "sknt", "gust", "vsby", "skyl1", "skyl2", "skyl3", "skyl4",
    )},
    **{name: pa.Column(pl.String, nullable=True)
       for name in ("wxcodes", "skyc1", "skyc2", "skyc3", "skyc4")},
    "p01i": pa.Column(pl.String, pa.Check(_amount), nullable=True),
}

ASOS_SCHEMA = pa.DataFrameSchema(
    {name: _asos_columns[name] for name in ASOS_COLUMNS},
    strict=True,
)


_runway_columns = {
    "airport_ident": pa.Column(pl.String, pa.Check.str_contains(r"\S")),
    "closed": pa.Column(pl.Int64, pa.Check.isin([0, 1])),
    "le_ident": pa.Column(pl.String, nullable=True),
    "he_ident": pa.Column(pl.String, nullable=True),
    "le_heading_degT": _number(pa.Check.in_range(0, 360)),
    "he_heading_degT": _number(pa.Check.in_range(0, 360)),
}

RUNWAY_SCHEMA = pa.DataFrameSchema(
    {name: _runway_columns[name] for name in RUNWAY_COLUMNS},
    strict=True,
)


# The published table is the data contract with the modelling side: these
# are the columns, types and timing guarantees they may rely on. Failures
# block publication.
_UTC = pl.Datetime("ms", "UTC")
_FEATURE_TYPES = {
    "Reporting_Airline": pl.String, "Dest": pl.String, "Distance": pl.Float64,
    "sched_hour_local": pl.Int8, "weekday": pl.Int8, "month": pl.Int8,
    "first_flight_of_day": pl.Boolean, "has_inbound": pl.Boolean, "in_status": pl.String,
    "wx_precip_trace": pl.Boolean, "wx_ceiling_layer": pl.Boolean, "wx_rain": pl.Boolean,
    "wx_snow": pl.Boolean, "wx_thunder": pl.Boolean, "wx_fog_mist": pl.Boolean,
    "leak_in_cancelled": pl.Boolean,
    **{name: pl.Int32 for name in (
        "sched_departures_30m", "sched_arrivals_30m", "day_n_scheduled_before_cutoff",
        "day_n_departed", "day_n_waiting", "recent_n_departed",
        "leak_day_n_cancelled_before_cutoff",
    )},
}
# Always defined for a departure; other features may be null and are
# handled per fold by the modelling side.
_NON_NULL_FEATURES = {
    *FEATURE_TIERS["t1_schedule"], "day_n_scheduled_before_cutoff", "day_n_departed",
    "day_n_waiting", "recent_n_departed", "has_inbound", "in_status",
}


def _frame_check(expression: pl.Expr, message: str) -> pa.Check:
    return pa.Check(
        lambda data: data.lazyframe.select(expression.fill_null(False).alias("ok")), error=message,
    )


def _before(column: str, limit: pl.Expr) -> pa.Check:
    return _frame_check(
        pl.col(column).is_null() | (pl.col(column) < limit), f"{column} must be before the deadline"
    )


def features_schema(
    airports: Collection[str] = TARGET_AIRPORTS,
    horizon: timedelta = PREDICTION_HORIZON,
    lag: timedelta = REALTIME_LAG,
    weather_max_age: timedelta = WEATHER_MAX_AGE,
) -> pa.DataFrameSchema:
    feature_columns = [name for names in FEATURE_TIERS.values() for name in names]
    columns = {
        "FlightDate": pa.Column(pl.Date),
        "Flight_Number_Reporting_Airline": pa.Column(pl.String),
        "Origin": pa.Column(pl.String, pa.Check.isin(list(airports))),
        SCHEDULED_DEPARTURE: pa.Column(_UTC),
        "cutoff_utc": pa.Column(_UTC),
        "label_known_utc": pa.Column(_UTC),
        TARGET: pa.Column(pl.Float64, pa.Check(_finite)),
        "Cancelled": pa.Column(pl.Boolean, pa.Check.eq(False)),
        "DepDel15": pa.Column(pl.Int8, pa.Check.isin([0, 1])),
        **{
            name: pa.Column(
                _FEATURE_TYPES.get(name, pl.Float64), nullable=name not in _NON_NULL_FEATURES,
            )
            for name in [*feature_columns, *LEAKY_COLUMNS]
        },
    }
    columns["in_status"] = pa.Column(pl.String, pa.Check.isin(list(INBOUND_STATUSES)))
    deadline = pl.col("cutoff_utc") - lag
    max_age = weather_max_age.total_seconds() / 60
    return pa.DataFrameSchema(
        columns,
        checks=[
            _frame_check(pl.col("cutoff_utc") == pl.col(SCHEDULED_DEPARTURE) - horizon, "Wrong cutoff"),
            _frame_check(
                pl.col("label_known_utc") == pl.col("UTC_DepTime") + lag, "Wrong label_known_utc"
            ),
            _frame_check(
                pl.col("DepDel15") == (pl.col(TARGET) >= LATE_THRESHOLD_MINUTES).cast(pl.Int8),
                "BTS DepDel15 disagrees with the departure delay",
            ),
            _before("in_event_utc", deadline),
            _before("wx_valid_utc", deadline),
            _frame_check(
                pl.col("wx_age_min").is_null() | pl.col("wx_age_min").is_between(0, max_age),
                "Weather report older than the maximum age",
            ),
        ],
        unique=["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin",
                SCHEDULED_DEPARTURE],
        strict=False,
    )
