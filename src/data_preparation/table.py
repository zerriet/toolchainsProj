"""Select the prediction targets and give every column a model-ready type.

Nothing is scaled, imputed or encoded here: those steps must be fitted on
each fold's training months (the modelling team's per-fold pipeline), or the
saved table would carry information from the test months.
"""

from datetime import timedelta

import polars as pl

from src.utils.cli import PipelineError
from src.utils.constants import (
    FEATURE_COLUMNS, KEY_COLUMNS, LEAKY_COLUMNS, REALTIME_LAG, SCHEDULED_DEPARTURE, TARGET,
)

_COUNT_COLUMNS = (
    "sched_departures_30m", "sched_arrivals_30m",
    "day_n_scheduled_before_cutoff", "day_n_departed", "day_n_waiting",
    "recent_n_departed", "leak_day_n_cancelled_before_cutoff",
)
_INTERNAL_COLUMNS = (
    "_row", "_deadline", "_sched_date_local",
    "in_sched_dep", "in_act_dep", "in_act_arr", "in_dep_delay", "in_arr_delay", "in_cancelled",
)


def select_targets(departures: pl.DataFrame) -> pl.DataFrame:
    """Keep departures that operated, which includes diverted flights.

    A diverted flight left the gate, so its departure delay is a real outcome.
    An operated flight without a departure delay is a data error, not a row to
    drop quietly.
    """
    operated = departures.filter(~pl.col("Cancelled"))
    missing = operated.filter(pl.col("DepDelay").is_null())
    if missing.height:
        raise ValueError(f"{missing.height} operated departures have no DepDelay; inspect the source")
    return operated


def check_weather_coverage(targets: pl.DataFrame) -> None:
    """Fail if any month has no weather at all: that means a missing weather
    file, not bad weather, and would otherwise publish null weather columns."""
    months = (
        targets.group_by(pl.col("FlightDate").dt.month_start().alias("month"))
        .agg(pl.col("wx_valid_utc").is_not_null().sum().alias("matched"))
        .filter(pl.col("matched") == 0)
        .sort("month")
    )
    if months.height:
        shown = ", ".join(f"{m:%Y-%m}" for m in months["month"].to_list()[:6])
        raise PipelineError(
            f"no weather report matched any departure in {months.height} month(s): {shown}. "
            f"Download the weather (scripts/01_download.py --source weather --start "
            f"{months['month'][0]:%Y-%m} --end {months['month'][-1]:%Y-%m})")


def model_ready(targets: pl.DataFrame, *, lag: timedelta = REALTIME_LAG) -> pl.DataFrame:
    """Add the label columns, fix types and order columns as keys, target,
    features, leaky comparison columns, then analysis metadata."""
    frame = (
        targets.drop(*(name for name in _INTERNAL_COLUMNS if name in targets.columns))
        .rename({"in_sched_arr": "in_sched_arr_utc"})
        .with_columns(
            pl.col("DepDelay").alias(TARGET),
            # When the label became known. The modelling side drops training
            # rows whose label was not yet known at the fold boundary.
            (pl.col("UTC_DepTime") + lag).alias("label_known_utc"),
            pl.col(*_COUNT_COLUMNS).cast(pl.Int32),
        )
        .drop("DepDelay")
    )
    leading = [*KEY_COLUMNS, TARGET, *FEATURE_COLUMNS, *LEAKY_COLUMNS]
    leading = list(dict.fromkeys(leading))  # Reporting_Airline is both a key and a feature
    metadata = [name for name in frame.columns if name not in leading]
    frame = frame.select(*leading, *metadata).sort(SCHEDULED_DEPARTURE, maintain_order=True)
    durations = [name for name, dtype in frame.schema.items() if isinstance(dtype, pl.Duration)]
    if durations:
        raise TypeError(f"Duration columns are not model-ready: {durations}")
    return frame
