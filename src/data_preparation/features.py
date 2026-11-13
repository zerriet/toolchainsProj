"""Build and save the processed flight features."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import polars as pl
from tqdm import tqdm

from src.utils.constants import FEATURES_PATH

from .months import Month
from .preprocess import STATION_TO_AIRPORT


def _window_totals(
    flights: pl.LazyFrame,
    events: pl.LazyFrame,
    start: pl.Expr,
    end: pl.Expr,
    **aggregates: pl.Expr,
) -> pl.LazyFrame:
    # Subtract the prefix strictly before the start from the prefix at the end.
    totals = (
        events.drop_nulls("_event_time")
        .group_by("Origin", "_event_time")
        .agg(**aggregates)
        .sort("_event_time")
        .with_columns(pl.col(*aggregates).cum_sum().over("Origin"))
    )
    for boundary, time, inclusive in (("_end", end, True), ("_start", start, False)):
        flights = (
            flights.with_columns(time.alias("_boundary"))
            .sort("_boundary")
            .join_asof(
                totals.rename({name: f"{boundary}{name}" for name in aggregates}),
                left_on="_boundary",
                right_on="_event_time",
                by="Origin",
                strategy="backward",
                allow_exact_matches=inclusive,
                check_sortedness=False,
                allow_parallel=False,
            )
            .drop("_boundary", "_event_time")
        )
    return flights.with_columns(
        (pl.col(f"_end{name}").fill_null(0) - pl.col(f"_start{name}").fill_null(0)).alias(name)
        for name in aggregates
    ).drop(*(f"{boundary}{name}" for name in aggregates for boundary in ("_end", "_start")))


def _add_airport_activity(flights: pl.LazyFrame) -> pl.LazyFrame:
    departure = pl.col("UTC_CRSDepTime")
    arrival = pl.col("UTC_CRSArrTime")
    start = departure - pl.duration(minutes=30)
    end = departure + pl.duration(minutes=30)
    departures = flights.select("Origin", departure.alias("_event_time"))
    arrivals = flights.select(pl.col("Dest").alias("Origin"), arrival.alias("_event_time"))
    delays = (
        flights.select("Origin", pl.col("UTC_DepTime").alias("_event_time"), "DepDelay")
        .drop_nulls("DepDelay")
        .with_columns(pl.col("DepDelay").dt.total_milliseconds().alias("_delay_ms"))
    )

    indexed = flights.with_row_index("_activity_order")
    result = indexed.select("_activity_order", "Origin", "Dest", departure, arrival)
    result = _window_totals(
        result, departures, start, end, scheduled_departure_count=pl.len().cast(pl.Int64)
    )
    result = _window_totals(
        result, arrivals, start, end, scheduled_arrival_count=pl.len().cast(pl.Int64)
    )
    result = _window_totals(
        result, delays, departure - pl.duration(hours=4), departure - pl.duration(hours=2),
        recent_departure_count=pl.len().cast(pl.Int64),
        _delay_sum=pl.col("_delay_ms").sum(),
        _delayed_count=(pl.col("_delay_ms") >= 15 * 60_000).cast(pl.Int64).sum(),
    )
    own_arrival = ((pl.col("Origin") == pl.col("Dest")) & arrival.is_between(start, end))
    recent_count = pl.col("recent_departure_count")
    activity = result.select(
        "_activity_order",
        pl.when(departure.is_not_null()).then(pl.col("scheduled_departure_count") - 1),
        pl.when(departure.is_not_null()).then(
            pl.col("scheduled_arrival_count") - own_arrival.fill_null(False).cast(pl.Int64)
        ).alias("scheduled_arrival_count"),
        pl.when(departure.is_not_null()).then(recent_count).alias("recent_departure_count"),
        pl.when(departure.is_null()).then(None)
        .when(recent_count == 0).then(0.0)
        .otherwise(pl.col("_delay_sum") / recent_count / 60_000)
        .alias("avg_dep_delay_minutes"),
        pl.when(recent_count > 0)
        .then(pl.col("_delayed_count") / recent_count)
        .alias("recent_departure_delay_rate"),
    )
    return indexed.join(activity, on="_activity_order", maintain_order="left").drop("_activity_order")


def _add_previous_leg(flights: pl.LazyFrame) -> pl.LazyFrame:
    scheduled = pl.col("UTC_CRSDepTime")
    cutoff = scheduled - pl.duration(hours=2)
    legs = (
        flights.select(
            "Tail_Number",
            scheduled.alias("_leg_departure"),
            pl.col("Dest").alias("_leg_destination"),
            pl.col("UTC_CRSArrTime").alias("_leg_scheduled_arrival"),
            pl.col("UTC_ArrTime").alias("_leg_actual_arrival"),
        )
        .drop_nulls(["_leg_departure", "Tail_Number"])
        .sort("_leg_departure", maintain_order=True)
    )
    inbound = pl.col("Origin") == pl.col("_leg_destination")
    arrived = pl.col("_leg_actual_arrival") <= cutoff
    return (
        flights.with_row_index("_leg_order")
        .sort("UTC_CRSDepTime")
        .join_asof(
            legs,
            left_on="UTC_CRSDepTime",
            right_on="_leg_departure",
            by="Tail_Number",
            strategy="backward",
            allow_exact_matches=False,
            check_sortedness=False,
        )
        .with_columns(
            pl.when(inbound)
            .then(scheduled - pl.col("_leg_scheduled_arrival"))
            .alias("scheduled_turnaround"),
            inbound.fill_null(False).alias("has_previous_flight"),
            (inbound & (pl.col("UTC_DepTime") < pl.col("_leg_actual_arrival")))
            .fill_null(False)
            .alias("_departed_before_inbound_arrival"),
            pl.when(~inbound.fill_null(False)).then(pl.lit("NA"))
            .when(arrived).then(pl.lit("T"))
            .otherwise(pl.lit("F"))
            .alias("previous_leg_arrived_by_cutoff"),
        )
        .sort("_leg_order")
        .drop(
            "_leg_order", "_leg_departure", "_leg_destination", "_leg_scheduled_arrival",
            "_leg_actual_arrival",
        )
    )


def _add_departure_weather(
    flights: pl.LazyFrame, weather: pl.LazyFrame, runways: pl.LazyFrame
) -> pl.LazyFrame:
    weather_time_type = weather.collect_schema()["valid"]
    cutoff = (
        pl.col("UTC_CRSDepTime").cast(weather_time_type) - pl.duration(hours=2)
    ).alias("_weather_cutoff")
    observations = weather.with_columns(
        pl.col("station").replace(STATION_TO_AIRPORT).alias("_weather_airport")
    )
    # Compute each airport/direction combination once, before matching flights.
    keys = ["_weather_airport", "drct"]
    offset = (pl.col("drct") - pl.col("runway_heading")).abs() % 180
    angles = (
        observations.select(keys)
        .filter(pl.col("drct").is_finite())
        .unique()
        .join(runways.drop_nulls("runway_heading"), left_on="_weather_airport", right_on="Origin")
        .group_by(keys)
        .agg(pl.min_horizontal(offset, 180 - offset).min().alias("min_runway_wind_angle"))
    )
    observations = observations.join(
        angles, on=keys, how="left", maintain_order="left"
    ).sort("valid", maintain_order=True)

    return (
        flights.with_row_index("_flight_order")
        .with_columns(cutoff)
        .sort("_weather_cutoff")
        .join_asof(
            observations,
            left_on="_weather_cutoff",
            right_on="valid",
            by_left="Origin",
            by_right="_weather_airport",
            strategy="backward",
            coalesce=False,
            check_sortedness=False,  # Both time keys are explicitly sorted above.
        )
        .with_columns((pl.col("_weather_cutoff") - pl.col("valid")).alias("freshness"))
        .sort("_flight_order")
        .drop("_flight_order", "_weather_cutoff", "valid")
    )


def _postprocess_features(features: pl.LazyFrame) -> pl.LazyFrame:
    angle = pl.col("min_runway_wind_angle")
    zero = pl.duration(milliseconds=0)
    invalid_schedule = pl.col("UTC_CRSArrTime") < pl.col("UTC_CRSDepTime")
    invalid_duration_or_distance = pl.any_horizontal(
        pl.col("UTC_CRSElapsedTime", "ActualElapsedTime", "AirTime", "TaxiOut", "TaxiIn") < zero,
        pl.col("Distance") < 0,
    )
    return (
        features.filter(
            pl.col("freshness").is_not_null(),
            ~pl.col("_departed_before_inbound_arrival"),
            ~invalid_schedule.fill_null(False),
            ~invalid_duration_or_distance.fill_null(False),
        )
        .with_columns(
            pl.col("recent_departure_delay_rate").fill_null(0.0),
            pl.col("precip_inches").fill_null(0.0),
            pl.col("scheduled_turnaround").fill_null(
                pl.col("scheduled_turnaround").median()
            ),
            pl.when(pl.col("sknt") == 0).then(angle.fill_null(0.0)).otherwise(angle)
            .alias("min_runway_wind_angle"),
        )
        .drop("drct", "_departed_before_inbound_arrival")
        .drop("p01i", strict=False)
        .drop_nulls(pl.exclude("skyl1", "skyc1", "skyl2", "skyc2"))
    )


def build_features(
    flights: pl.DataFrame,
    weather: pl.DataFrame,
    runway_headings: pl.DataFrame,
    *,
    verbose: bool = False,
    month: Month | None = None,
) -> pl.DataFrame:
    """Build the feature dataset from preprocessed inputs and save it as Parquet.

    Attach runway, scheduled traffic, prior delay, and weather features.
    Set verbose to print execution stages and elapsed times.
    """
    timestamp_type = weather.schema["valid"]
    if not isinstance(timestamp_type, pl.Datetime) or timestamp_type.time_zone is None:
        raise ValueError("Weather valid must be a timezone-aware datetime")

    runways = runway_headings.lazy()
    runway_counts = runways.group_by("Origin").agg(pl.col("open_runway_count").first())
    def report(message: str) -> None:
        if verbose:
            tqdm.write(f"      {message}")

    def collect_step(label: str, plan: pl.LazyFrame) -> pl.DataFrame:
        report(label)
        start = perf_counter()
        frame = plan.collect()
        report(f"Completed in {perf_counter() - start:.1f}s ({frame.height:,} rows)")
        return frame

    result = collect_step("Matching previous aircraft legs", _add_previous_leg(flights.lazy()))
    result = collect_step(
        "Counting scheduled traffic and calculating recent departure delays",
        _add_airport_activity(result.lazy()),
    )
    result = collect_step(
        "Joining runway counts and matching weather at the two-hour cutoff",
        result.lazy()
        .join(runway_counts, on="Origin", how="left", maintain_order="left")
        .with_columns(pl.col("open_runway_count").fill_null(0))
        .pipe(_add_departure_weather, weather.lazy(), runways),
    )

    output_path = FEATURES_PATH
    if month is not None:
        start, end = month.utc_bounds()
        scheduled = pl.col("UTC_CRSDepTime")
        result = result.filter(
            scheduled.is_between(start, end, closed="left")
            | (scheduled.is_null() & pl.col("FlightDate").is_between(
                month.start, month.end, closed="left"
            ))
        )
        output_path = month.features_path()

    result = collect_step(
        "Filling feature defaults and dropping incomplete flights",
        _postprocess_features(result.lazy()),
    )
    report(f"Writing feature Parquet to {output_path}")
    write_start = perf_counter()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_path.parent) as directory:
        staged = Path(directory) / output_path.name
        result.write_parquet(staged)
        staged.replace(output_path)
    report(f"Completed Parquet write in {perf_counter() - write_start:.1f}s")
    return result
