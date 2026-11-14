"""Build tiered prediction features at the two-hour cutoff.

For a departure scheduled at T, the cutoff is C = T - PREDICTION_HORIZON.
Timetable facts (scheduled times) are known in advance and may be used up to
C, or beyond it for the +/- 30 minute traffic counts. An observed event (a
gate departure, an arrival, a weather report) is usable only if it happened
before the deadline D = C - REALTIME_LAG, the assumed publication delay.

The tier logic is ported from the validated legacy study pipeline
(legacy/study/pipeline.py), keyed by origin airport instead of hard-coding
PIT, and extended with the traffic and runway features from the November
12 pipeline, assigned to tiers by Xinran on 13 November.
"""

from collections.abc import Collection
from datetime import timedelta

import airportsdata
import duckdb
import polars as pl

from src.utils.constants import (
    INBOUND_MAX_GAP, LATE_THRESHOLD_MINUTES, PREDICTION_HORIZON, REALTIME_LAG,
    TARGET_AIRPORTS, WEATHER_MAX_AGE,
)


def _minutes(duration: pl.Expr) -> pl.Expr:
    return duration.dt.total_milliseconds() / 60_000


def _sql_interval(duration: timedelta) -> str:
    return f"INTERVAL {int(duration.total_seconds())} SECOND"


def _local_time(column: str, airport_column: str, airports: Collection[str]) -> pl.Expr:
    """Convert a UTC timestamp to naive local time at each row's airport."""
    zones = airportsdata.load("IATA")
    expr = pl.lit(None, dtype=pl.Datetime("ms"))
    for airport in airports:
        zone = zones[airport]["tz"]
        local = pl.col(column).dt.convert_time_zone(zone).dt.replace_time_zone(None)
        expr = pl.when(pl.col(airport_column) == airport).then(local).otherwise(expr)
    return expr


def _departures(legs: pl.DataFrame, airports: Collection[str], horizon: timedelta,
                lag: timedelta) -> pl.DataFrame:
    """All scheduled departures from the target airports, cancelled ones included."""
    scheduled = pl.col("UTC_CRSDepTime")
    local = _local_time("UTC_CRSDepTime", "Origin", airports)
    return (
        legs.filter(pl.col("Origin").is_in(airports) & scheduled.is_not_null())
        .with_row_index("_row")
        .with_columns(
            (scheduled - horizon).alias("cutoff_utc"),
            (scheduled - horizon - lag).alias("_deadline"),
            local.dt.hour().cast(pl.Int8).alias("sched_hour_local"),
            local.dt.weekday().cast(pl.Int8).alias("weekday"),
            local.dt.month().cast(pl.Int8).alias("month"),
            local.dt.date().alias("_sched_date_local"),
        )
    )


def _sql_features(legs: pl.DataFrame, departures: pl.DataFrame, horizon_lag: dict) -> pl.DataFrame:
    """Counts and inbound matches that need self-joins, written as DuckDB SQL."""
    late = LATE_THRESHOLD_MINUTES
    inbound_gap = horizon_lag["inbound_gap"]
    con = duckdb.connect()
    try:
        con.sql("SET TimeZone = 'UTC'")
        con.register("legs", legs.select(
            "Origin", "Dest", "Tail_Number", "FlightDate", "DepDelay", "ArrDelay", "Cancelled",
            pl.col("UTC_CRSDepTime").alias("sched_dep"),
            pl.col("UTC_CRSArrTime").alias("sched_arr"),
            pl.col("UTC_DepTime").alias("act_dep"),
            # A diverted flight never arrived at its scheduled destination.
            pl.when(~pl.col("Diverted")).then(pl.col("UTC_ArrTime")).alias("act_arr"),
        ).to_arrow())
        con.register("deps", departures.select(
            "_row", "Origin", "Tail_Number", "FlightDate",
            pl.col("UTC_CRSDepTime").alias("sched_dep"),
            pl.col("cutoff_utc").alias("cutoff"),
            pl.col("_deadline").alias("deadline"),
        ).to_arrow())

        frame = con.sql(f"""
            WITH
            -- t1: timetable traffic within 30 minutes either side of departure.
            -- Every scheduled flight counts, including ones cancelled later.
            t1_dep AS (
                SELECT d._row, count(o.sched_dep) - 1 AS sched_departures_30m
                FROM deps d JOIN legs o
                  ON o.Origin = d.Origin
                 AND o.sched_dep BETWEEN d.sched_dep - INTERVAL 30 MINUTE
                                     AND d.sched_dep + INTERVAL 30 MINUTE
                GROUP BY d._row
            ),
            t1_arr AS (
                SELECT d._row, count(a.sched_arr) AS sched_arrivals_30m
                FROM deps d LEFT JOIN legs a
                  ON a.Dest = d.Origin
                 AND a.sched_arr BETWEEN d.sched_dep - INTERVAL 30 MINUTE
                                     AND d.sched_dep + INTERVAL 30 MINUTE
                GROUP BY d._row
            ),
            -- t2: departures from the same airport, same local day, scheduled
            -- before the cutoff. "Departed" needs a gate departure before the
            -- deadline. Everything else is waiting, including flights that
            -- were later cancelled: that was not known at the cutoff.
            t2_day AS (
                SELECT d._row,
                    count(o.sched_dep) AS day_n_scheduled_before_cutoff,
                    count(*) FILTER (WHERE o.act_dep < d.deadline) AS day_n_departed,
                    avg(o.DepDelay) FILTER (WHERE o.act_dep < d.deadline) AS day_mean_dep_delay_min,
                    avg(CAST(o.DepDelay >= {late} AS DOUBLE)) FILTER (WHERE o.act_dep < d.deadline)
                        AS day_frac_late,
                    -- Leak: BTS has no cancellation time, so this was not necessarily known.
                    count(*) FILTER (WHERE o.Cancelled) AS leak_day_n_cancelled_before_cutoff
                FROM deps d LEFT JOIN legs o
                  ON o.Origin = d.Origin AND o.FlightDate = d.FlightDate AND o.sched_dep < d.cutoff
                GROUP BY d._row
            ),
            -- t2: gate departures from the airport between T-4h and the deadline.
            t2_recent AS (
                SELECT d._row,
                    count(o.act_dep) AS recent_n_departed,
                    avg(o.DepDelay) AS recent_mean_dep_delay_min,
                    avg(CAST(o.DepDelay >= {late} AS DOUBLE)) AS recent_frac_late
                FROM deps d LEFT JOIN legs o
                  ON o.Origin = d.Origin
                 AND o.act_dep >= d.sched_dep - INTERVAL 4 HOUR AND o.act_dep < d.deadline
                GROUP BY d._row
            ),
            -- Leak: the whole day's outcome at the airport, ignoring the cutoff.
            leak_day AS (
                SELECT Origin, FlightDate,
                    avg(CAST(DepDelay >= {late} AS DOUBLE)) AS leak_day_frac_late
                FROM legs WHERE NOT Cancelled GROUP BY ALL
            ),
            -- t3: the inbound leg is the same tail's latest arrival at this
            -- airport scheduled before this departure, within the gap, and after
            -- the tail's previous departure from here (otherwise it fed an
            -- earlier turn). Cancelled inbound legs stay candidates: at the
            -- cutoff they look overdue, and excluding them would use the final
            -- cancellation status.
            candidates AS (
                SELECT d._row,
                    i.sched_dep AS in_sched_dep, i.sched_arr AS in_sched_arr,
                    i.act_dep AS in_act_dep, i.act_arr AS in_act_arr,
                    i.DepDelay AS in_dep_delay, i.ArrDelay AS in_arr_delay,
                    i.Cancelled AS in_cancelled,
                    row_number() OVER (PARTITION BY d._row
                                       ORDER BY i.sched_arr DESC, i.sched_dep DESC, i.Origin) AS rk
                FROM deps d JOIN legs i
                  ON i.Dest = d.Origin AND i.Tail_Number = d.Tail_Number
                 AND i.sched_arr <= d.sched_dep
                 AND i.sched_arr > d.sched_dep - {_sql_interval(inbound_gap)}
            ),
            previous_departure AS (
                SELECT d._row, max(p.sched_dep) AS prev_dep
                FROM deps d JOIN legs p
                  ON p.Origin = d.Origin AND p.Tail_Number = d.Tail_Number
                 AND p.sched_dep < d.sched_dep
                 AND p.sched_dep > d.sched_dep - {_sql_interval(inbound_gap)}
                GROUP BY d._row
            ),
            inbound AS (
                SELECT c.* EXCLUDE (rk)
                FROM candidates c LEFT JOIN previous_departure p USING (_row)
                WHERE c.rk = 1 AND (p.prev_dep IS NULL OR p.prev_dep < c.in_sched_arr)
            )
            SELECT d._row,
                t1_dep.sched_departures_30m, t1_arr.sched_arrivals_30m,
                t2_day.* EXCLUDE (_row), t2_recent.* EXCLUDE (_row),
                leak_day.leak_day_frac_late,
                inbound.* EXCLUDE (_row)
            FROM deps d
            JOIN t1_dep USING (_row) JOIN t1_arr USING (_row)
            JOIN t2_day USING (_row) JOIN t2_recent USING (_row)
            LEFT JOIN leak_day ON leak_day.Origin = d.Origin AND leak_day.FlightDate = d.FlightDate
            LEFT JOIN inbound USING (_row)
        """).pl()
    finally:
        con.close()
    timestamps = ["in_sched_dep", "in_sched_arr", "in_act_dep", "in_act_arr"]
    return frame.with_columns(pl.col(*timestamps).cast(pl.Datetime("ms", "UTC")))


def _inbound_status(frame: pl.DataFrame, airports: Collection[str]) -> pl.DataFrame:
    """Classify the inbound leg using only what was observable by the deadline."""
    cutoff, deadline = pl.col("cutoff_utc"), pl.col("_deadline")
    status = (
        pl.when(pl.col("in_sched_arr").is_null()).then(pl.lit("none"))
        .when(pl.col("in_act_arr") < deadline).then(pl.lit("arrived"))
        # BTS DepTime is the gate departure at the inbound's origin.
        .when(pl.col("in_act_dep") < deadline).then(pl.lit("airborne"))
        .when(pl.col("in_sched_dep") < cutoff).then(pl.lit("overdue"))
        .otherwise(pl.lit("not_due"))
    )
    arrival_date = _local_time("in_sched_arr", "Origin", airports).dt.date()
    return frame.with_columns(status.alias("in_status")).with_columns(
        (pl.col("in_status") != "none").alias("has_inbound"),
        pl.when(pl.col("in_status") == "arrived").then(pl.col("in_arr_delay"))
        .when(pl.col("in_status") == "airborne").then(pl.col("in_dep_delay"))
        .when(pl.col("in_status") == "overdue").then(_minutes(cutoff - pl.col("in_sched_dep")))
        .alias("in_known_delay_min"),
        # When the information behind in_status became true; checked against
        # the deadline before publication. Scheduled times are timetable facts.
        pl.when(pl.col("in_status") == "arrived").then(pl.col("in_act_arr"))
        .when(pl.col("in_status") == "airborne").then(pl.col("in_act_dep"))
        .alias("in_event_utc"),
        _minutes(pl.col("UTC_CRSDepTime") - pl.col("in_sched_arr")).alias("in_sched_turnaround_min"),
        # No inbound scheduled to land here earlier on the same local day.
        (arrival_date != pl.col("_sched_date_local")).fill_null(True).alias("first_flight_of_day"),
        (pl.col("UTC_DepTime") < pl.col("in_act_arr")).fill_null(False).alias("tail_swap_suspected"),
        pl.col("in_arr_delay").alias("leak_in_arr_delay_min"),
        pl.col("in_cancelled").alias("leak_in_cancelled"),
    )


def _runway_wind_angle(weather: pl.DataFrame, runways: pl.DataFrame) -> pl.DataFrame:
    """Smallest angle between the reported wind and any open runway axis."""
    offset = (pl.col("wx_drct") - pl.col("runway_heading")).abs() % 180
    angles = (
        weather.select("airport", "wx_drct").filter(pl.col("wx_drct").is_finite()).unique()
        .join(runways.drop_nulls("runway_heading"), left_on="airport", right_on="Origin")
        .group_by("airport", "wx_drct")
        .agg(pl.min_horizontal(offset, 180 - offset).min().alias("wx_runway_wind_angle"))
    )
    angle = pl.col("wx_runway_wind_angle")
    return weather.join(angles, on=["airport", "wx_drct"], how="left", maintain_order="left").with_columns(
        # Calm wind has no crosswind: angle 0 is the rule behind the fill.
        pl.when(pl.col("wx_sknt") == 0).then(angle.fill_null(0.0)).otherwise(angle)
        .alias("wx_runway_wind_angle_filled")
    )


def _attach_weather(frame: pl.DataFrame, weather: pl.DataFrame, max_age: timedelta) -> pl.DataFrame:
    """Latest report strictly before the deadline, if it is at most max_age old at the cutoff."""
    weather = weather.with_columns(pl.col("wx_valid_utc").cast(pl.Datetime("ms", "UTC")))
    matched = (
        frame.sort("_deadline")
        .join_asof(
            weather.drop("station").sort("wx_valid_utc"),
            left_on="_deadline", right_on="wx_valid_utc",
            by_left="Origin", by_right="airport",
            strategy="backward", allow_exact_matches=False, coalesce=False,
            check_sortedness=False,
        )
        .drop("airport", strict=False)  # Polars keeps only the left key
        .sort("_row")
    )
    age = _minutes(pl.col("cutoff_utc") - pl.col("wx_valid_utc"))
    fresh = (age <= max_age.total_seconds() / 60).fill_null(False)
    weather_columns = [name for name in weather.columns if name not in ("airport", "station")]
    return matched.with_columns(
        *[pl.when(fresh).then(pl.col(name)).alias(name) for name in weather_columns],
        pl.when(fresh).then(age).alias("wx_age_min"),
    )


def build_features(
    legs: pl.DataFrame,
    weather: pl.DataFrame,
    runways: pl.DataFrame,
    *,
    airports: Collection[str] = TARGET_AIRPORTS,
    horizon: timedelta = PREDICTION_HORIZON,
    lag: timedelta = REALTIME_LAG,
    weather_max_age: timedelta = WEATHER_MAX_AGE,
    inbound_gap: timedelta = INBOUND_MAX_GAP,
) -> pl.DataFrame:
    """Return every scheduled departure from the airports with tiered features.

    legs: preprocessed BTS flights touching the airports, cancelled and diverted
    ones included. weather: preprocessed ASOS reports. runways: preprocessed
    runway headings. Cancelled departures are still returned here so callers
    can count them; select_targets keeps the operated ones.
    """
    departures = _departures(legs, airports, horizon, lag)
    sql = _sql_features(legs, departures, {"inbound_gap": inbound_gap})
    frame = departures.join(sql, on="_row", how="left", maintain_order="left")
    frame = _inbound_status(frame, airports)
    weather = _runway_wind_angle(weather, runways)
    frame = _attach_weather(frame, weather, weather_max_age)
    return frame.with_columns(
        (pl.col("day_n_scheduled_before_cutoff") - pl.col("day_n_departed")).alias("day_n_waiting"),
    )
