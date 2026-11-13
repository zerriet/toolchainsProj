"""Pandera gates adapted from teammate c5a8872; failures stop publication."""
import pandera.polars as pa
import polars as pl


def frame_check(fn, message):
    return pa.Check(lambda data: data.lazyframe.select(fn().fill_null(False).alias("ok")), error=message)


def hhmm(column):
    return frame_check(lambda: (pl.col(column) >= 0) & (pl.col(column) <= 2400) &
                       (pl.col(column) % 100 < 60), f"Invalid {column}")


def before_cutoff(column):
    return frame_check(lambda: pl.col(column).is_null() | (pl.col(column) < pl.col("cutoff_utc")),
                       f"{column} must be strictly before cutoff")


LEGS = pa.DataFrameSchema({
    "FlightDate": pa.Column(nullable=False),
    "Reporting_Airline": pa.Column(str),
    "Flight_Number_Reporting_Airline": pa.Column(str),
    "CRSDepTime": pa.Column(int), "CRSArrTime": pa.Column(int),
    "CRSElapsedTime": pa.Column(float, pa.Check.gt(0)),
    "Cancelled": pa.Column(float, pa.Check.isin([0., 1.])),
    "Diverted": pa.Column(float, pa.Check.isin([0., 1.])),
    "sched_dep_utc": pa.Column(nullable=False),
    "sched_arr_utc": pa.Column(nullable=True),
}, checks=[hhmm("CRSDepTime"), hhmm("CRSArrTime"),
           frame_check(lambda: pl.col("sched_arr_utc").is_null() |
                       (pl.col("sched_arr_utc") > pl.col("sched_dep_utc")), "Arrival must follow departure")],
    unique=["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest", "sched_dep_utc"])

DEPARTURES = pa.DataFrameSchema({
    "Origin": pa.Column(str, pa.Check.eq("PIT")),
    "Cancelled": pa.Column(float, pa.Check.eq(0.)),
    "DepDel15": pa.Column(float, pa.Check.isin([0., 1.])),
    "DepDelay": pa.Column(float),
    "cutoff_utc": pa.Column(nullable=False),
    "in_status": pa.Column(str, pa.Check.isin(
        ["none", "arrived", "gate_departed", "not_observed_departed", "not_due"])),
}, checks=[before_cutoff("in_info_time"), before_cutoff("wx_info_time"),
           frame_check(lambda: pl.col("cutoff_utc") == pl.col("sched_dep_utc") - pl.duration(hours=2), "Wrong cutoff"),
           frame_check(lambda: pl.col("DepDel15") == (pl.col("DepDelay") >= 15).cast(pl.Float64), "Label disagrees with delay"),
           frame_check(lambda: pl.col("wx_age_minutes").is_null() |
                       pl.col("wx_age_minutes").is_between(0, 180), "Stale/future weather")],
    unique=["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "sched_dep_utc"])


def finite(frame):
    cols = [c for c, dtype in frame.schema.items() if dtype in (pl.Float32, pl.Float64)]
    if frame.filter(pl.any_horizontal(*[pl.col(c).is_not_null() & ~pl.col(c).is_finite() for c in cols])).height:
        raise ValueError("Nonfinite numeric input")


def check_legs(frame):
    finite(frame)
    LEGS.validate(frame, lazy=True)


def check_departures(frame):
    finite(frame)
    DEPARTURES.validate(frame, lazy=True)
