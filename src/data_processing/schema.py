"""Pandera schemas for the selected flight, weather, and runway fields."""

import pandera.polars as pa
import polars as pl

from src.utils.constants import ASOS_COLUMNS, BTS_COLUMNS, RUNWAY_COLUMNS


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
        "sknt", "gust", "vsby", "skyl1", "skyl2", "precip_inches",
    )},
    **{name: pa.Column(pl.String, nullable=True)
       for name in ("wxcodes", "skyc1", "skyc2")},
    "p01i": pa.Column(pl.String, pa.Check(_amount), nullable=True),
    "trace_precip": pa.Column(pl.Boolean),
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
