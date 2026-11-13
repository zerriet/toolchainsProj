"""Adapted from feature/full-pipeline-models@c5a8872 (teammate/Claude-assisted).

Raw BTS + ASOS  ->  data/study/clean/pit_departures.parquet (one row per operated PIT departure).

  uv run python -m study.pipeline

Every step logs its row count to results/study/counts.csv so the numbers in the talk
can be regenerated. Event timestamps are restricted to C = scheduled departure (UTC) - 2 h.
Archive publication times and final tail assignments remain availability assumptions. Columns prefixed `leak_` deliberately
ignore the cutoff and exist only to size the leak; they are never used in the
default evaluation tiers.
"""

from pathlib import Path

import airportsdata
import duckdb
import polars as pl

from .checks import check_departures, check_legs
from flightdelaypredictor.loadData import flight_months
from .download import verified_flight_month, verify_weather
from .provenance import ROOT, STUDY, RESULTS, write_manifest, write_parquet
import argparse

RAW = ROOT / "data" / "flights"
INTERIM = STUDY / "interim"
CLEAN = STUDY / "clean"
PIT_TZ = "America/New_York"
# Airports absent from the airportsdata package (checked by hand).
TZ_MANUAL = {"PBI": "America/New_York"}

BTS_COLS = {
    "FlightDate": pl.Date,
    "Reporting_Airline": pl.Utf8,
    "Tail_Number": pl.Utf8,
    "Flight_Number_Reporting_Airline": pl.String,
    "Origin": pl.Utf8,
    "Dest": pl.Utf8,
    "CRSDepTime": pl.Int64,
    "DepTime": pl.Int64,
    "DepDelay": pl.Float64,
    "DepDel15": pl.Float64,
    "CRSArrTime": pl.Int64,
    "ArrTime": pl.Int64,
    "ArrDelay": pl.Float64,
    "Cancelled": pl.Float64,
    "CancellationCode": pl.Utf8,
    "Diverted": pl.Float64,
    "Distance": pl.Float64,
    "CRSElapsedTime": pl.Float64,
}

COUNTS: list[dict] = []


def log(step: str, n: int, note: str = "") -> None:
    COUNTS.append({"step": step, "rows": n, "note": note})
    print(f"{step:<55} {n:>10,}  {note}")


# ---------------------------------------------------------------- extract
def extract_legs(months: list[tuple[int, int]], directory=RAW) -> tuple[pl.DataFrame, list[Path]]:
    """Use exactly the requested months; collect PIT-touching rows only.

    Verified ZIPs are re-extracted by the existing downloader, so stale edited CSVs
    cannot bypass the input snapshot. Each month is scanned before concatenation.
    """
    parts, inputs = [], []
    n_nat = 0
    for year, month in months:
        path = verified_flight_month(year, month, directory)
        inputs.extend([path.with_suffix(".zip"), path])
        raw = pl.scan_csv(path, infer_schema=False)
        month_count = raw.select(pl.len()).collect().item()
        n_nat += month_count
        selected = raw.filter((pl.col("Origin").str.strip_chars() == "PIT") |
                              (pl.col("Dest").str.strip_chars() == "PIT"))
        selected = selected.select(list(BTS_COLS)).with_columns(
            pl.all().str.strip_chars().replace("", None)
        ).collect(engine="streaming")
        selected = selected.with_columns(
            pl.col("FlightDate").str.to_date("%Y-%m-%d"),
            *[pl.col(c).cast(dtype) for c, dtype in BTS_COLS.items() if c != "FlightDate"],
        )
        if selected.filter((pl.col("FlightDate").dt.year() != year) |
                           (pl.col("FlightDate").dt.month() != month)).height:
            raise ValueError(f"PIT-touching dates outside requested {year}-{month:02d}")
        if selected.is_empty():
            raise ValueError(f"No PIT-touching records for {year}-{month:02d}")
        log(f"{year}-{month:02d} nationwide", month_count)
        log(f"{year}-{month:02d} PIT departures", selected.filter(pl.col("Origin") == "PIT").height)
        log(f"{year}-{month:02d} PIT cancellations", selected.filter((pl.col("Origin") == "PIT") & (pl.col("Cancelled") == 1)).height)
        log(f"{year}-{month:02d} PIT arrivals", selected.filter(pl.col("Dest") == "PIT").height)
        parts.append(selected)
    legs = pl.concat(parts)
    log("BTS nationwide rows", n_nat)
    log("BTS PIT-touching rows", legs.height)
    return legs, inputs


# ---------------------------------------------------------------- time
def hhmm_minutes(col: str) -> pl.Expr:
    """BTS hhmm local clock (2400 allowed) -> minutes after local midnight."""
    c = pl.col(col)
    return (c // 100) * 60 + c % 100


def local_to_utc(df: pl.DataFrame, tz_col: str, naive_col: str, out: str) -> pl.DataFrame:
    """Localize a naive local datetime with a per-row time zone, then convert to UTC.

    Clock times that do not exist (spring-forward gap) or occur twice (fall-back hour)
    become null instead of being guessed; `{out}_dst` records which ("gap"/"ambiguous").
    """
    pieces = []
    for (tz,), g in df.group_by(tz_col):
        strict = pl.col(naive_col).dt.replace_time_zone(tz, ambiguous="null", non_existent="null")
        lenient = pl.col(naive_col).dt.replace_time_zone(tz, ambiguous="earliest", non_existent="null")
        pieces.append(
            g.with_columns(
                strict.dt.convert_time_zone("UTC").alias(out),
                pl.when(lenient.is_null()).then(pl.lit("gap"))
                .when(strict.is_null()).then(pl.lit("ambiguous"))
                .otherwise(None).alias(f"{out}_dst"),
            )
        )
    return pl.concat(pieces)


def add_utc_times(legs: pl.DataFrame) -> pl.DataFrame:
    tz = {code: a["tz"] for code, a in airportsdata.load("IATA").items()}
    icao = airportsdata.load("ICAO")
    airports = set(legs["Origin"]) | set(legs["Dest"])
    for a in sorted(airports - tz.keys()):
        if "K" + a in icao:
            tz[a] = icao["K" + a]["tz"]
        elif a in TZ_MANUAL:
            tz[a] = TZ_MANUAL[a]
            log(f"timezone for {a} set by hand: {TZ_MANUAL[a]}", 0)
    missing = sorted(a for a in airports if a not in tz)
    if missing:
        raise ValueError(f"no timezone for airports {missing}")
    legs = legs.with_columns(
        pl.col("Origin").replace_strict(tz).alias("origin_tz"),
        pl.col("Dest").replace_strict(tz).alias("dest_tz"),
        (pl.col("FlightDate").cast(pl.Datetime("us")) +
         pl.duration(minutes=hhmm_minutes("CRSDepTime"))).alias("_dep_local"),
    )
    legs = local_to_utc(legs, "origin_tz", "_dep_local", "sched_dep_utc")
    if legs["sched_dep_utc"].null_count():
        raise ValueError("Ambiguous/nonexistent scheduled departure: inspect raw records; no rows dropped")
    # Elapsed schedule minutes are authoritative. Adding 24 UTC hours to an
    # arrival clock on the wrong local date is incorrect across DST transitions.
    legs = legs.with_columns(
        (pl.col("sched_dep_utc") + pl.duration(minutes=pl.col("CRSElapsedTime")))
        .alias("sched_arr_utc")
    )
    pieces = []
    for (zone,), group in legs.group_by("dest_tz"):
        clock = pl.col("sched_arr_utc").dt.convert_time_zone(zone)
        matches = ((clock.dt.hour().cast(pl.Int64) * 60 + clock.dt.minute()) ==
                   (hhmm_minutes("CRSArrTime") % 1440))
        group = group.with_columns((~matches.fill_null(False)).alias("arrival_clock_mismatch"))
        # Keep target rows; an inconsistent arrival cannot feed an inbound match.
        group = group.with_columns(
            pl.when(~pl.col("arrival_clock_mismatch")).then(pl.col("sched_arr_utc"))
            .otherwise(None).alias("sched_arr_utc"))
        pieces.append(group)
    legs = pl.concat(pieces).with_columns(
        pl.when(pl.col("DepTime").is_not_null()).then(
            pl.col("sched_dep_utc") + pl.duration(minutes=pl.col("DepDelay")))
        .otherwise(None).alias("act_dep_utc"),
        pl.when(pl.col("ArrTime").is_not_null() & (pl.col("Diverted") == 0)).then(
            pl.col("sched_arr_utc") + pl.duration(minutes=pl.col("ArrDelay")))
        .otherwise(None).alias("act_arr_utc"),
    ).drop("_dep_local", "sched_dep_utc_dst")
    return legs


# ---------------------------------------------------------------- weather
WX_NUM = ["tmpf", "dwpf", "sknt", "gust", "vsby", "p01i"]


def normalize_weather(raw: pl.DataFrame, *, conflict_report: Path | None = None) -> pl.DataFrame:
    """Normalize all four sky layers; absent weather is never assumed clear.

    Trace precipitation keeps a flag and uses 0.001 inches as an explicit numeric
    encoding, not as a claimed measured quantity. Missing codes remain unknown.
    """
    required = {"station", "valid", "wxcodes", *WX_NUM,
                *[f"sky{k}{i}" for i in range(1, 5) for k in ("c", "l")]}
    if missing := required - set(raw.columns):
        raise ValueError(f"Missing weather columns: {sorted(missing)}")
    raw = raw.select(sorted(required)).with_columns(
        pl.all().cast(pl.String).str.strip_chars().replace(["", "M"], None))
    if raw.filter(~pl.col("station").is_in(["PIT", "KPIT"]) | pl.col("station").is_null()).height:
        raise ValueError("Weather contains a station other than KPIT")
    sky_codes = ["FEW", "SCT", "BKN", "OVC", "VV", "CLR", "SKC", "NSC", "NCD"]
    if raw.filter(pl.any_horizontal(*[pl.col(f"skyc{i}").is_not_null() &
                   ~pl.col(f"skyc{i}").is_in(sky_codes) for i in range(1, 5)])).height:
        raise ValueError("Unknown sky code; cannot assume clear conditions")
    raw = raw.with_columns(
        pl.col("valid").str.to_datetime("%Y-%m-%d %H:%M").dt.replace_time_zone("UTC").alias("wx_time"),
        (pl.col("p01i") == "T").fill_null(False).alias("wx_precip_trace"),
        pl.col("p01i").replace("T", "0.001"),
    ).with_columns(*[pl.col(c).cast(pl.Float64) for c in WX_NUM + [f"skyl{i}" for i in range(1, 5)]])
    numeric = WX_NUM + [f"skyl{i}" for i in range(1, 5)]
    if raw.filter(pl.any_horizontal(*[pl.col(c).is_not_null() & ~pl.col(c).is_finite() for c in numeric])).height:
        raise ValueError("Nonfinite weather measurement")
    nonnegative = ["sknt", "gust", "vsby", "p01i"] + [f"skyl{i}" for i in range(1, 5)]
    if raw.filter(pl.any_horizontal(*[pl.col(c) < 0 for c in nonnegative])).height:
        raise ValueError("Negative wind/visibility/precipitation/sky height")
    raw = raw.unique()  # byte-equivalent selected reports may repeat
    if raw["wx_time"].null_count():
        raise ValueError("Missing weather timestamps")
    conflicts = raw.filter(pl.col("wx_time").is_duplicated())
    if conflicts.height and conflict_report is None:
        raise ValueError("Missing or conflicting weather timestamps; inspect reports instead of picking first")
    if conflict_report is not None:
        conflict_report.parent.mkdir(parents=True, exist_ok=True)
        conflicts.sort("wx_time").write_csv(conflict_report)
        if conflicts.height:
            print(f"Quarantined {conflicts.height} conflicting weather rows at {conflicts['wx_time'].n_unique()} timestamp(s): {conflict_report}")
    raw = raw.filter(~pl.col("wx_time").is_duplicated())
    ceiling = [pl.when(pl.col(f"skyc{i}").is_in(["BKN", "OVC", "VV"]))
               .then(pl.col(f"skyl{i}")) for i in range(1, 5)]
    has_layer = pl.any_horizontal(*[pl.col(f"skyc{i}").is_in(["BKN", "OVC", "VV"]).fill_null(False)
                                    for i in range(1, 5)])
    unknown_height = pl.any_horizontal(*[
        pl.col(f"skyc{i}").is_in(["BKN", "OVC", "VV"]).fill_null(False) & pl.col(f"skyl{i}").is_null()
        for i in range(1, 5)])
    reported_sky = pl.any_horizontal(*[pl.col(f"skyc{i}").is_not_null() for i in range(1, 5)])
    raw = raw.with_columns(
        has_layer.alias("wx_ceiling_layer"),
        (~reported_sky | unknown_height).alias("wx_ceiling_unknown"),
        pl.when(~reported_sky | unknown_height).then(None)
        .when(has_layer).then(pl.min_horizontal(*ceiling)).otherwise(12000.0)
        .alias("wx_ceiling_ft_filled"),
    )
    codes = pl.col("wxcodes")
    return raw.select(
        "wx_time", "wx_precip_trace", "wx_ceiling_layer", "wx_ceiling_unknown", "wx_ceiling_ft_filled",
        *[pl.col(c).alias(f"wx_{c}") for c in WX_NUM],
        pl.coalesce("gust", "sknt").alias("wx_gust_filled"),
        codes.str.contains("SN").alias("wx_snow"),
        codes.str.contains("TS").alias("wx_thunder"),
        codes.str.contains("RA|DZ").alias("wx_rain"),
        codes.str.contains("FG|BR").alias("wx_fog_mist"),
    ).sort("wx_time")


def load_weather(years: list[int]) -> tuple[pl.DataFrame, list[Path]]:
    paths = [verify_weather(year) for year in years]
    raw = pl.concat([pl.read_csv(path, infer_schema=False) for path in paths])
    wx = normalize_weather(raw, conflict_report=RESULTS / "weather_conflicts.csv")
    log("ASOS distinct reports", wx.height)
    return wx, [p for path in paths for p in (path, path.with_suffix(".json"))]


# ---------------------------------------------------------------- features
def build(legs: pl.DataFrame, wx: pl.DataFrame, weather_lag_minutes: int = 10) -> pl.DataFrame:
    if weather_lag_minutes < 0:
        raise ValueError("Weather availability lag must be nonnegative")
    con = duckdb.connect()
    con.sql("SET TimeZone = 'UTC'")  # otherwise DuckDB returns timestamps in the machine's zone
    con.register("legs", legs.to_arrow())

    deps = legs.filter(pl.col("Origin") == "PIT").with_columns(
        (pl.col("sched_dep_utc") - pl.duration(hours=2)).alias("cutoff_utc"),
        pl.col("sched_dep_utc").dt.convert_time_zone(PIT_TZ).alias("sched_dep_local"),
    )
    con.register("deps", deps.to_arrow())

    # Tier 2: scheduled PIT gate departures earlier on the same local day.
    # Recorded gate events strictly before C are used regardless of final
    # cancellation status (a flight can leave the gate, return, then cancel).
    # "Waiting" means no recorded gate departure before C, not a known cancel.
    day = con.sql("""
        SELECT d.FlightDate, d.Reporting_Airline, d.Flight_Number_Reporting_Airline, d.sched_dep_utc,
          count(o.sched_dep_utc)                                                   AS pit_n_sched_before,
          count(*) FILTER (o.act_dep_utc < d.cutoff_utc)      AS pit_n_departed,
          avg(o.DepDelay) FILTER (o.act_dep_utc < d.cutoff_utc) AS pit_mean_delay_departed,
          avg(CAST(o.DepDelay >= 15 AS DOUBLE)) FILTER (o.act_dep_utc < d.cutoff_utc) AS pit_frac_late_departed,
          -- Missing or later gate event: do not infer a final cancellation.
          count(o.sched_dep_utc) - count(*) FILTER (o.act_dep_utc < d.cutoff_utc)      AS pit_n_waiting,
          -- leak: BTS has no cancellation time, so whether this was known at C is unknown
          count(*) FILTER (o.Cancelled = 1)                                        AS leak_pit_n_cancelled
        FROM deps d
        LEFT JOIN legs o
          ON o.Origin = 'PIT' AND o.FlightDate = d.FlightDate AND o.sched_dep_utc < d.cutoff_utc
        GROUP BY ALL
    """).pl()
    # Leak: the whole day's outcome at PIT, regardless of the cutoff (includes this flight).
    leak_day = con.sql("""
        SELECT FlightDate, avg(CAST(DepDelay >= 15 AS DOUBLE)) AS leak_day_frac_late
        FROM legs WHERE Origin='PIT' AND Cancelled=0 GROUP BY 1
    """).pl()
    day = day.join(leak_day, on="FlightDate", how="left")

    # Tier 3: the inbound leg of the same tail. The inbound is the latest PIT
    # arrival of that tail scheduled before this departure, within 12 h, and
    # after the tail's previous PIT departure (otherwise it fed an earlier turn).
    inbound = con.sql("""
        WITH cand AS (
          SELECT d.FlightDate, d.Reporting_Airline, d.Flight_Number_Reporting_Airline, d.sched_dep_utc, d.cutoff_utc,
                 i.sched_dep_utc AS in_sched_dep, i.sched_arr_utc AS in_sched_arr,
                 i.act_dep_utc AS in_act_dep, i.act_arr_utc AS in_act_arr,
                 i.DepDelay AS in_dep_delay, i.ArrDelay AS in_arr_delay, i.Cancelled AS in_cancelled,
                 row_number() OVER (PARTITION BY d.FlightDate, d.Reporting_Airline, d.Flight_Number_Reporting_Airline, d.sched_dep_utc
                                    ORDER BY i.sched_arr_utc DESC) AS rk
          FROM deps d JOIN legs i
            ON i.Dest = 'PIT' AND i.Tail_Number = d.Tail_Number
           AND i.sched_arr_utc <= d.sched_dep_utc
           AND i.sched_arr_utc >  d.sched_dep_utc - INTERVAL 12 HOUR
          WHERE d.Tail_Number IS NOT NULL
        ),
        prev_dep AS (
          SELECT d.FlightDate, d.Reporting_Airline, d.Flight_Number_Reporting_Airline, d.sched_dep_utc,
                 max(p.sched_dep_utc) AS prev_pit_dep
          FROM deps d JOIN deps p
            ON p.Tail_Number = d.Tail_Number AND p.sched_dep_utc < d.sched_dep_utc
           AND p.sched_dep_utc > d.sched_dep_utc - INTERVAL 12 HOUR
          GROUP BY ALL
        )
        SELECT c.* EXCLUDE (rk), p.prev_pit_dep
        FROM cand c LEFT JOIN prev_dep p USING (FlightDate, Reporting_Airline, Flight_Number_Reporting_Airline, sched_dep_utc)
        WHERE c.rk = 1 AND (p.prev_pit_dep IS NULL OR p.prev_pit_dep < c.in_sched_arr)
    """).pl()

    C = pl.col("cutoff_utc")
    inbound = inbound.with_columns(
        # Final cancellation never erases an already recorded gate/arrival event.
        # Missing departure is a retrospective absence, not a confirmed status.
        pl.when((pl.col("in_act_arr") < C)).then(pl.lit("arrived"))
        .when((pl.col("in_act_dep") < C)).then(pl.lit("gate_departed"))
        .when(pl.col("in_sched_dep") < C).then(pl.lit("not_observed_departed"))
        .otherwise(pl.lit("not_due"))
        .alias("in_status"),
    ).with_columns(
        pl.when(pl.col("in_status") == "arrived").then(pl.col("in_arr_delay"))
        .when(pl.col("in_status") == "gate_departed").then(pl.col("in_dep_delay"))
        .otherwise(None)
        .alias("in_known_delay"),
        pl.when(pl.col("in_status") == "not_observed_departed")
        .then((C - pl.col("in_sched_dep")).dt.total_minutes().cast(pl.Float64))
        .otherwise(None).alias("in_elapsed_since_schedule_min"),
        # Time stamp of the information used; checked to be < cutoff.
        pl.when(pl.col("in_status") == "arrived").then(pl.col("in_act_arr"))
        .when(pl.col("in_status") == "gate_departed").then(pl.col("in_act_dep"))
        .when(pl.col("in_status") == "not_observed_departed").then(pl.col("in_sched_dep"))
        .otherwise(None)
        .alias("in_info_time"),
        ((pl.col("sched_dep_utc") - pl.col("in_sched_arr")).dt.total_minutes()).alias("in_sched_turn_min"),
        # Inbound scheduled to land at PIT on the same local calendar day as this departure.
        (pl.col("in_sched_arr").dt.convert_time_zone(PIT_TZ).dt.date()
         == pl.col("sched_dep_utc").dt.convert_time_zone(PIT_TZ).dt.date()).alias("in_same_day"),
        pl.col("in_arr_delay").alias("leak_in_arr_delay"),
        pl.col("in_cancelled").alias("leak_in_cancelled"),
    ).select(
        "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "sched_dep_utc",
        "in_status", "in_known_delay", "in_elapsed_since_schedule_min", "in_info_time", "in_sched_turn_min", "in_same_day",
        "leak_in_arr_delay", "leak_in_cancelled",
    )

    keys = ["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "sched_dep_utc"]
    df = deps.join(day, on=keys, how="left").join(inbound, on=keys, how="left")
    df = df.with_columns(
        pl.col("in_status").is_null().alias("no_inbound_leg"),
        pl.col("in_status").fill_null("none"),
    )

    # Observation time is not publication time. This lag is an ASSUMPTION,
    # recorded in provenance and intended for sensitivity checks, not a proof.
    wx = wx.with_columns((pl.col("wx_time") + pl.duration(minutes=weather_lag_minutes)).alias("wx_info_time"))
    df = df.sort("cutoff_utc").join_asof(
        wx.sort("wx_info_time"), left_on="cutoff_utc", right_on="wx_info_time",
        strategy="backward", allow_exact_matches=False,
    )
    stale = (pl.col("cutoff_utc") - pl.col("wx_time")) > pl.duration(hours=3)
    weather_columns = [c for c in wx.columns]
    df = df.with_columns(*[pl.when(~stale).then(pl.col(c)).otherwise(None).alias(c)
                           for c in weather_columns])
    df = df.with_columns(((pl.col("cutoff_utc") - pl.col("wx_time")).dt.total_seconds() / 60)
                         .alias("wx_age_minutes"))
    con.close()

    # Schedule features plus a separately allowlisted retrospective inbound flag.
    loc = pl.col("sched_dep_local")
    df = df.with_columns(
        loc.dt.hour().alias("sched_hour"),
        loc.dt.weekday().alias("weekday"),
        loc.dt.month().alias("month"),
        # This is not the aircraft's first flight: only PIT-touching legs are loaded.
        (~pl.col("in_same_day").fill_null(False)).alias("no_same_day_pit_inbound"),
        (pl.col("FlightDate").dt.strftime("%Y-%m")).alias("ym"),
    )
    return df


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Build the optional study table; leaves monthly outputs untouched")
    parser.add_argument("--start-year", type=int, default=2023)
    parser.add_argument("--end-year", type=int, default=2025)
    parser.add_argument("--month", type=int)
    parser.add_argument("--weather-lag-minutes", type=int, default=10)
    args = parser.parse_args(argv)
    if args.weather_lag_minutes < 0:
        parser.error("weather-lag-minutes must be nonnegative")
    months = flight_months(args.start_year, args.end_year, args.month)
    COUNTS.clear()
    legs, inputs = extract_legs(months)
    legs = add_utc_times(legs)
    check_legs(legs)
    log("Arrival-clock inconsistencies retained; excluded from inbound candidates",
        legs.filter(pl.col("arrival_clock_mismatch")).height)
    wx, wx_inputs = load_weather(sorted({y for y, _ in months}))
    df = build(legs, wx, args.weather_lag_minutes)
    log("PIT departures before cancellation filter", df.height)
    log("Cancelled PIT departures excluded from target", df.filter(pl.col("Cancelled") == 1).height)
    df = df.filter(pl.col("Cancelled") == 0)
    # Missing operated labels and duplicate keys are validation errors, not a
    # silent change to the modelling population.
    if df.is_empty():
        raise ValueError("No operated PIT targets; inspect source coverage")
    check_departures(df)
    df = df.sort("sched_dep_utc")
    leg_path, target_path = INTERIM / "pit_legs.parquet", CLEAN / "pit_departures.parquet"
    write_parquet(legs, leg_path)
    write_parquet(df, target_path)
    RESULTS.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(COUNTS).write_csv(RESULTS / "counts.csv")
    write_manifest(CLEAN / "manifest.json", inputs + wx_inputs, {
        "months": months, "weather_availability_lag_minutes_assumed": args.weather_lag_minutes,
        "weather_max_observation_age_minutes": 180,
        "weather_timestamp_conflicts": "quarantine all reports at conflicting timestamps; see weather_conflicts.csv",
        "inbound_is_retrospective_tail_assignment": True,
        "boundary": "No pre-period buffer; first-day inbound/weather history may be incomplete",
    }, [leg_path, target_path])
    print(f"Wrote {df.height:,} model targets to {target_path}")


if __name__ == "__main__":
    main()
