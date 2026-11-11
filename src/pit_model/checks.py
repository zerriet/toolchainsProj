"""Pandera checks. Any failure raises and stops the pipeline."""

import pandera.polars as pa
import polars as pl


def frame_check(expr_fn, error: str) -> pa.Check:
    """Row-wise check on the whole frame; expr_fn() returns a boolean polars expression."""
    return pa.Check(lambda data: data.lazyframe.select(expr_fn().alias("ok")), error=error)


def _valid_hhmm(col: str) -> pa.Check:
    return frame_check(
        lambda: (pl.col(col) % 100 < 60) & (pl.col(col) >= 0) & (pl.col(col) <= 2400),
        f"{col} is not a valid hhmm time",
    )


LEGS = pa.DataFrameSchema(
    {
        "CRSDepTime": pa.Column(int),
        "CRSArrTime": pa.Column(int),
        "Cancelled": pa.Column(float, pa.Check.isin([0.0, 1.0])),
        "sched_dep_utc": pa.Column(nullable=False),
        "sched_arr_utc": pa.Column(nullable=False),
    },
    checks=[
        _valid_hhmm("CRSDepTime"),
        _valid_hhmm("CRSArrTime"),
        frame_check(lambda: pl.col("sched_arr_utc") > pl.col("sched_dep_utc"),
                    "scheduled arrival not after scheduled departure"),
        frame_check(lambda: (pl.col("sched_arr_utc") - pl.col("sched_dep_utc")).dt.total_hours() < 14,
                    "scheduled block time >= 14 h (time-zone error?)"),
    ],
)


def _before_cutoff(col: str) -> pa.Check:
    return frame_check(
        lambda: pl.col(col).is_null() | (pl.col(col) < pl.col("cutoff_utc")),
        f"{col} is not before the T-2h cutoff (leak)",
    )


DEPARTURES = pa.DataFrameSchema(
    {
        "Cancelled": pa.Column(float, pa.Check.eq(0.0, error="canceled flight left in target")),
        "DepDel15": pa.Column(float, pa.Check.isin([0.0, 1.0]), nullable=False),
        "Origin": pa.Column(str, pa.Check.eq("PIT")),
        "in_status": pa.Column(str, pa.Check.isin(
            ["none", "arrived", "airborne", "late_to_leave", "not_due"])),
    },
    checks=[
        _before_cutoff("in_info_time"),
        _before_cutoff("wx_info_time"),
        frame_check(lambda: pl.col("DepDel15") == (pl.col("DepDelay") >= 15).cast(pl.Float64),
                    "DepDel15 disagrees with DepDelay"),
    ],
    unique=["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "sched_dep_utc"],
)


def check_legs(df: pl.DataFrame) -> None:
    LEGS.validate(df, lazy=True)


def check_departures(df: pl.DataFrame) -> None:
    DEPARTURES.validate(df, lazy=True)
