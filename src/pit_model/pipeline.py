"""Raw BTS + ASOS  ->  data/clean/pit_departures.parquet (one row per operated PIT departure).

  uv run python src/pit_model/pipeline.py

Every step logs its row count to results/counts.csv so the numbers in the talk
can be regenerated. Feature columns are computed as known at the cutoff
C = scheduled departure (UTC) - 2 h. Columns prefixed `leak_` deliberately
ignore the cutoff and exist only to size the leak; they are never used in the
honest tiers.
"""

import io
import zipfile
from pathlib import Path

import airportsdata
import duckdb
import polars as pl

from checks import check_departures, check_legs

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
CLEAN = ROOT / "data" / "clean"
RESULTS = ROOT / "results"
PIT_TZ = "America/New_York"
# Airports absent from the airportsdata package (checked by hand).
TZ_MANUAL = {"PBI": "America/New_York"}

BTS_COLS = {
    "FlightDate": pl.Date,
    "Reporting_Airline": pl.Utf8,
    "Tail_Number": pl.Utf8,
    "Flight_Number_Reporting_Airline": pl.Int64,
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
}

COUNTS: list[dict] = []


def log(step: str, n: int, note: str = "") -> None:
    COUNTS.append({"step": step, "rows": n, "note": note})
    print(f"{step:<55} {n:>10,}  {note}")


# ---------------------------------------------------------------- extract
def extract_legs() -> pl.DataFrame:
    """All legs that depart from or arrive at PIT, every status kept."""
    parts, n_nat = [], 0
    files = sorted((RAW / "bts").glob("bts_*.zip"))
    for z in files:
        with zipfile.ZipFile(z) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".csv"))
            df = pl.read_csv(
                io.BytesIO(zf.read(name)),
                columns=list(BTS_COLS),
                schema_overrides=BTS_COLS,
            )
        n_nat += df.height
        parts.append(df.filter((pl.col("Origin") == "PIT") | (pl.col("Dest") == "PIT")))
    legs = pl.concat(parts)
    log(f"bts: flights nationwide ({len(files)} monthly files)", n_nat)
    log("bts: legs touching PIT", legs.height)
    log("  of which PIT departures", legs.filter(pl.col("Origin") == "PIT").height)
    log("  of which PIT arrivals (inbound legs)", legs.filter(pl.col("Dest") == "PIT").height)
    return legs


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
        (pl.col("FlightDate").cast(pl.Datetime("us")) + pl.duration(minutes=hhmm_minutes("CRSDepTime"))).alias("_dep_local"),
        (pl.col("FlightDate").cast(pl.Datetime("us")) + pl.duration(minutes=hhmm_minutes("CRSArrTime"))).alias("_arr_local"),
    )
    legs = local_to_utc(legs, "origin_tz", "_dep_local", "sched_dep_utc")
    legs = local_to_utc(legs, "dest_tz", "_arr_local", "sched_arr_utc")
    for kind, note in [("gap", "clock time skipped at spring-forward"),
                       ("ambiguous", "clock time occurs twice at fall-back")]:
        bad = legs.filter((pl.col("sched_dep_utc_dst") == kind) | (pl.col("sched_arr_utc_dst") == kind))
        log(f"legs with a DST-{kind} scheduled time (dropped)", bad.height,
            f"{note}; {bad.filter(pl.col('Origin') == 'PIT').height} are PIT departures")
    legs = legs.drop_nulls(["sched_dep_utc", "sched_arr_utc"]).drop("sched_dep_utc_dst", "sched_arr_utc_dst")
    # Scheduled arrival is on the departure date in local time; if that is before
    # departure, the flight crosses midnight.
    legs = legs.with_columns(
        pl.when(pl.col("sched_arr_utc") <= pl.col("sched_dep_utc"))
        .then(pl.col("sched_arr_utc") + pl.duration(days=1))
        .otherwise(pl.col("sched_arr_utc"))
        .alias("sched_arr_utc")
    )
    # Actual times = schedule + signed delay (avoids hhmm midnight ambiguity).
    legs = legs.with_columns(
        (pl.col("sched_dep_utc") + pl.duration(minutes=pl.col("DepDelay"))).alias("act_dep_utc"),
        (pl.col("sched_arr_utc") + pl.duration(minutes=pl.col("ArrDelay"))).alias("act_arr_utc"),
    ).drop("_dep_local", "_arr_local")
    return legs


# ---------------------------------------------------------------- weather
WX_NUM = ["tmpf", "dwpf", "sknt", "gust", "vsby", "skyl1", "p01i"]


def load_weather() -> pl.DataFrame:
    frames = [
        pl.read_csv(p, null_values=["M"], infer_schema_length=0)
        for p in sorted((RAW / "asos").glob("kpit_*.csv"))
    ]
    wx = pl.concat(frames)
    log("asos: KPIT reports received", wx.height)
    wx = wx.with_columns(
        pl.col("valid").str.to_datetime("%Y-%m-%d %H:%M").dt.replace_time_zone("UTC").alias("wx_time"),
        # 'T' = trace precipitation: a measured non-zero amount below 0.01 in.
        pl.col("p01i").str.replace("^T$", "0.001"),
    )
    wx = wx.with_columns([pl.col(c).cast(pl.Float64, strict=False) for c in WX_NUM])
    wx = wx.unique("wx_time", keep="first").sort("wx_time")
    log("asos: after removing duplicate timestamps", wx.height)
    codes = pl.col("wxcodes").fill_null("")
    wx = wx.select(
        "wx_time",
        *[pl.col(c).alias(f"wx_{c}") for c in WX_NUM],
        codes.str.contains("SN").alias("wx_snow"),
        codes.str.contains("TS").alias("wx_thunder"),
        codes.str.contains("RA|DZ").alias("wx_rain"),
        codes.str.contains("FG|BR").alias("wx_fog_mist"),
        (pl.col("skyc1").is_in(["BKN", "OVC", "VV"])).alias("wx_ceiling_layer"),
    )
    # A blank gust means "no gust reported", not "not measured": METAR only reports gusts when present.
    # A ceiling only exists when the lowest layer is broken/overcast/obscured; otherwise it is unlimited.
    # Both are filled by rule (counted here), and the raw columns keep their nulls.
    log("asos: gust blank -> filled with sustained wind (no gust)", wx.filter(pl.col("wx_gust").is_null() & pl.col("wx_sknt").is_not_null()).height)
    no_ceiling = ~pl.col("wx_ceiling_layer")
    log("asos: no BKN/OVC/VV layer -> ceiling filled as 12,000 ft (unlimited)", wx.filter(no_ceiling).height)
    wx = wx.with_columns(
        pl.coalesce("wx_gust", "wx_sknt").alias("wx_gust_filled"),
        pl.when(no_ceiling).then(12000.0).otherwise(pl.col("wx_skyl1")).alias("wx_ceiling_ft_filled"),
    )
    return wx


# ---------------------------------------------------------------- features
def build(legs: pl.DataFrame, wx: pl.DataFrame) -> pl.DataFrame:
    con = duckdb.connect()
    con.sql("SET TimeZone = 'UTC'")  # otherwise DuckDB returns timestamps in the machine's zone
    con.register("legs", legs.to_arrow())

    deps = legs.filter(pl.col("Origin") == "PIT").with_columns(
        (pl.col("sched_dep_utc") - pl.duration(hours=2)).alias("cutoff_utc"),
        pl.col("sched_dep_utc").dt.convert_time_zone(PIT_TZ).alias("sched_dep_local"),
    )
    con.register("deps", deps.to_arrow())

    # Tier 2: PIT departures earlier the same local day, as known at the cutoff.
    # A delay is known once the flight has actually left (act_dep < C).
    # A flight scheduled before C that has not left is known to be at least
    # (C - sched) late. BTS has no cancellation timestamp, so we cannot know
    # whether a cancellation was public by C: a canceled flight is treated as
    # "not left yet", and the cancellation count is used only in the leaky set.
    day = con.sql("""
        SELECT d.FlightDate, d.Reporting_Airline, d.Flight_Number_Reporting_Airline, d.sched_dep_utc,
          count(o.sched_dep_utc)                                                   AS pit_n_sched_before,
          count(*) FILTER (o.Cancelled = 0 AND o.act_dep_utc < d.cutoff_utc)      AS pit_n_departed,
          avg(o.DepDelay) FILTER (o.Cancelled = 0 AND o.act_dep_utc < d.cutoff_utc) AS pit_mean_delay_departed,
          avg(CAST(o.DepDelay >= 15 AS DOUBLE)) FILTER (o.Cancelled = 0 AND o.act_dep_utc < d.cutoff_utc) AS pit_frac_late_departed,
          -- A canceled flight looks, at the cutoff, like one that has not left yet.
          count(*) FILTER (o.Cancelled = 1 OR o.act_dep_utc >= d.cutoff_utc)      AS pit_n_waiting,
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
        # What is known about the inbound at the cutoff. A canceled inbound has no
        # known cancellation time, so it is judged by its schedule only: due to
        # leave before C but not gone (late_to_leave), or not due yet (not_due).
        pl.when((pl.col("in_cancelled") == 0) & (pl.col("in_act_arr") < C)).then(pl.lit("arrived"))
        .when((pl.col("in_cancelled") == 0) & (pl.col("in_act_dep") < C)).then(pl.lit("airborne"))
        .when(pl.col("in_sched_dep") < C).then(pl.lit("late_to_leave"))
        .otherwise(pl.lit("not_due"))
        .alias("in_status"),
    ).with_columns(
        pl.when(pl.col("in_status") == "arrived").then(pl.col("in_arr_delay"))
        .when(pl.col("in_status") == "airborne").then(pl.col("in_dep_delay"))
        .when(pl.col("in_status") == "late_to_leave")
        .then((C - pl.col("in_sched_dep")).dt.total_minutes().cast(pl.Float64))
        .otherwise(None)
        .alias("in_known_delay"),
        # Time stamp of the information used; checked to be < cutoff.
        pl.when(pl.col("in_status") == "arrived").then(pl.col("in_act_arr"))
        .when(pl.col("in_status") == "airborne").then(pl.col("in_act_dep"))
        .when(pl.col("in_status") == "late_to_leave").then(pl.col("in_sched_dep"))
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
        "in_status", "in_known_delay", "in_info_time", "in_sched_turn_min", "in_same_day",
        "leak_in_arr_delay", "leak_in_cancelled",
    )

    keys = ["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "sched_dep_utc"]
    df = deps.join(day, on=keys, how="left").join(inbound, on=keys, how="left")
    df = df.with_columns(
        pl.col("in_status").is_null().alias("no_inbound_leg"),
        pl.col("in_status").fill_null("none"),
    )

    # Tier 4: last KPIT report strictly before the cutoff (at most 3 h old).
    df = df.sort("cutoff_utc").join_asof(
        wx.with_columns(pl.col("wx_time").alias("wx_info_time")),
        left_on="cutoff_utc", right_on="wx_time", strategy="backward",
        tolerance="3h", allow_exact_matches=False,
    ).drop("wx_time")

    # Tier 1 schedule features (all known weeks ahead).
    loc = pl.col("sched_dep_local")
    df = df.with_columns(
        loc.dt.hour().alias("sched_hour"),
        loc.dt.weekday().alias("weekday"),
        loc.dt.month().alias("month"),
        # Only PIT legs are loaded, so "first flight" = no inbound landing at PIT earlier the same local day.
        (~pl.col("in_same_day").fill_null(False)).alias("first_flight_of_day"),
        (pl.col("FlightDate").dt.strftime("%Y-%m")).alias("ym"),
    )
    return df


def main() -> None:
    INTERIM.mkdir(parents=True, exist_ok=True)
    CLEAN.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(exist_ok=True)

    legs = extract_legs()
    dup = legs.height - legs.unique(["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest"]).height
    log("duplicate legs (date, carrier, flight no., route) dropped", dup)
    legs = legs.unique(["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest"], keep="first")
    legs = add_utc_times(legs)
    # BTS occasionally lists a scheduled arrival clock time earlier than departure on a short
    # flight; the midnight rollover then makes it a ~22 h flight. Caught by the pandera block check.
    bad_block = (pl.col("sched_arr_utc") - pl.col("sched_dep_utc")).dt.total_hours() >= 14
    log("legs with impossible scheduled block time >= 14 h (dropped)", legs.filter(bad_block).height,
        "CRSArrTime before CRSDepTime on short flights")
    legs = legs.filter(~bad_block)
    check_legs(legs)
    legs.write_parquet(INTERIM / "pit_legs.parquet")

    wx = load_weather()
    df = build(legs, wx)

    n_dep = df.height
    canc = df.filter(pl.col("Cancelled") == 1)
    log("PIT departures (before target filter)", n_dep)
    log("  canceled -> excluded from target", canc.height,
        f"{canc.filter(pl.col('DepDel15').is_not_null()).height} of them still carry a DepDel15 label")
    df = df.filter(pl.col("Cancelled") == 0)
    nolab = df.filter(pl.col("DepDel15").is_null()).height
    log("  operated but no DepDel15 label -> dropped", nolab)
    df = df.filter(pl.col("DepDel15").is_not_null())
    log("PIT departures in modeling table", df.height)
    log("  with no tail number (inbound unknowable)", df.filter(pl.col("Tail_Number").is_null()).height)
    log("  with no inbound leg within 12 h (filled: in_status='none')", df.filter(pl.col("no_inbound_leg")).height)
    log("  first flight of the aircraft's day at PIT (no same-day inbound)", df["first_flight_of_day"].sum())
    log("  with no KPIT report in 3 h before cutoff (weather left null)", df.filter(pl.col("wx_info_time").is_null()).height)
    for c in ["wx_gust", "wx_skyl1", "wx_vsby", "wx_sknt"]:
        log(f"  {c} missing in matched report (left null)", df[c].is_null().sum())

    check_departures(df)
    df = df.sort("sched_dep_utc")
    df.write_parquet(CLEAN / "pit_departures.parquet")
    pl.DataFrame(COUNTS).write_csv(RESULTS / "counts.csv")
    print(f"\nwrote {CLEAN / 'pit_departures.parquet'} and results/counts.csv")


if __name__ == "__main__":
    main()
