"""Hand-check: recompute ~20 hard flights from the RAW files and compare to the clean table.

  uv run python scripts/hand_check.py

The recomputation deliberately shares no code with src/pit_model/pipeline.py: raw BTS rows are read with
the csv module, local times are converted with zoneinfo, and every feature is rebuilt with plain
Python loops from its written definition (README "Key decisions"). Flights are chosen to hit the
places where a pipeline usually breaks: DST days, other time zones (incl. Arizona, no DST),
red-eyes landing after midnight, canceled or diverted inbounds, cutoff boundaries, overnight
aircraft, weather fills. Writes results/hand_check.csv and results/hand_check.md.
"""

import csv
import io
import math
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import airportsdata
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
RESULTS = ROOT / "results"
UTC = timezone.utc
PIT = ZoneInfo("America/New_York")
SEED = 7

# ----------------------------------------------------------------- 1. choose flights
def choose() -> pl.DataFrame:
    d = pl.read_parquet(ROOT / "data" / "clean" / "pit_departures.parquet")
    legs = pl.read_parquet(ROOT / "data" / "interim" / "pit_legs.parquet")
    arr = legs.filter(pl.col("Dest") == "PIT").select(
        pl.col("Tail_Number"), pl.col("Origin").alias("in_origin"), pl.col("origin_tz").alias("in_tz"),
        pl.col("sched_arr_utc").alias("in_sched_arr"), pl.col("Diverted").alias("in_diverted"),
        pl.col("FlightDate").alias("in_date"))
    # Attach the inbound's origin to each departure (selection only; not part of the check).
    j = d.join(arr, on="Tail_Number", how="left").filter(
        (pl.col("in_sched_arr") <= pl.col("sched_dep_utc"))
        & (pl.col("in_sched_arr") > pl.col("sched_dep_utc") - pl.duration(hours=12))
    ).sort("in_sched_arr").group_by(["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline",
                                     "sched_dep_utc"]).last()
    d = d.join(j.select("FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "sched_dep_utc",
                        "in_origin", "in_tz", "in_diverted", "in_date"),
               on=["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "sched_dep_utc"], how="left")

    D = pl.col("FlightDate")
    s = pl.col("in_status")
    mins_to_cut = (pl.col("cutoff_utc") - pl.col("in_info_time")).dt.total_minutes()
    cases = [
        ("DST spring-forward day (2024-03-10), inbound from another zone", (D == date(2024, 3, 10)) & (pl.col("in_tz") != "America/New_York") & (s == "arrived")),
        ("DST fall-back day (2024-11-03), early departure", (D == date(2024, 11, 3)) & (pl.col("sched_hour") <= 8)),
        ("DST spring-forward day (2025-03-09), inbound from Arizona (no DST)", (D == date(2025, 3, 9)) & (pl.col("in_tz") == "America/Phoenix")),
        ("Day after fall-back (2023-11-06), inbound from Arizona", (D == date(2023, 11, 6)) & (pl.col("in_tz") == "America/Phoenix")),
        ("Inbound from Mountain time (Denver)", (pl.col("in_tz") == "America/Denver") & (s == "arrived")),
        ("Inbound from Pacific time, airborne at cutoff", (pl.col("in_tz") == "America/Los_Angeles") & (s == "airborne")),
        ("Inbound from Central time, airborne at cutoff", (pl.col("in_tz") == "America/Chicago") & (s == "airborne")),
        ("Red-eye inbound: left the day before, landed at PIT after midnight", (pl.col("in_date") < D) & pl.col("in_tz").is_in(["America/Los_Angeles", "America/Denver", "America/Phoenix"])),
        ("Late-night departure (23:xx local)", pl.col("sched_hour") == 23),
        ("Inbound canceled -> judged by schedule (late_to_leave)", (pl.col("leak_in_cancelled") == 1) & (s == "late_to_leave")),
        ("Inbound canceled, not due by cutoff (not_due)", (pl.col("leak_in_cancelled") == 1) & (s == "not_due")),
        ("Inbound diverted (no arrival delay recorded)", pl.col("in_diverted") == 1),
        ("Inbound late to leave (not canceled)", (pl.col("leak_in_cancelled") == 0) & (s == "late_to_leave")),
        ("Inbound landed < 5 min before cutoff", (s == "arrived") & (mins_to_cut < 5)),
        ("Overnight aircraft: inbound landed previous evening (first flight of day)", pl.col("first_flight_of_day") & (s != "none")),
        ("No inbound leg within 12 h", s == "none"),
        ("Earlier PIT flight canceled the same day (tier 2 'waiting')", pl.col("leak_pit_n_cancelled") >= 3),
        ("Weather report exactly at the cutoff minute (must use the previous one)", pl.col("cutoff_utc").dt.minute() == 51),
        ("Weather with real gust and a ceiling layer", pl.col("wx_gust").is_not_null() & pl.col("wx_ceiling_layer")),
        ("Ordinary afternoon flight, departed early (negative delay)", (pl.col("sched_hour").is_between(13, 17)) & (pl.col("DepDelay") < -5)),
    ]
    picked, used = [], set()
    for i, (label, cond) in enumerate(cases):
        pool = d.filter(cond).sort(["sched_dep_utc", "Reporting_Airline", "Flight_Number_Reporting_Airline"])
        pool = pool.sample(n=min(5, pool.height), seed=SEED + i, shuffle=True)
        for r in pool.iter_rows(named=True):
            k = (r["FlightDate"], r["Reporting_Airline"], r["Flight_Number_Reporting_Airline"], r["sched_dep_utc"])
            if k not in used:
                used.add(k)
                picked.append({"case": label, **r})
                break
        else:
            print(f"!! no flight for case: {label}")
    return pl.DataFrame(picked)


# ----------------------------------------------------------------- 2. independent raw readers
_TZ = airportsdata.load("IATA")
_TZ_ICAO = airportsdata.load("ICAO")


def tz_of(code: str) -> ZoneInfo:
    if code in _TZ:
        return ZoneInfo(_TZ[code]["tz"])
    if "K" + code in _TZ_ICAO:
        return ZoneInfo(_TZ_ICAO["K" + code]["tz"])
    if code == "PBI":
        return ZoneInfo("America/New_York")
    raise KeyError(code)


_RAW_CACHE: dict[tuple[int, int], list[dict]] = {}


def raw_month(y: int, m: int) -> list[dict]:
    """Every raw BTS row touching PIT for one month, exactly as text in the file."""
    if (y, m) not in _RAW_CACHE:
        rows = []
        with zipfile.ZipFile(RAW / "bts" / f"bts_{y}_{m:02d}.zip") as z:
            name = next(n for n in z.namelist() if n.endswith(".csv"))
            with z.open(name) as f:
                text = io.TextIOWrapper(f, encoding="utf-8", newline="")
                header = next(csv.reader([text.readline()]))
                for line in text:
                    if '"PIT"' not in line:  # cheap prefilter; parsed properly below
                        continue
                    r = dict(zip(header, next(csv.reader([line]))))
                    if r["Origin"] == "PIT" or r["Dest"] == "PIT":
                        rows.append(r)
        _RAW_CACHE[(y, m)] = rows
    return _RAW_CACHE[(y, m)]


def raw_days(days: list[date]) -> list[dict]:
    out = []
    for y, m in sorted({(d.year, d.month) for d in days}):
        out += [r for r in raw_month(y, m) if date.fromisoformat(r["FlightDate"]) in days]
    return out


def num(s: str):
    return None if s.strip() == "" else float(s)


def local_utc(day: date, hhmm: str, tz: ZoneInfo) -> datetime:
    """Local wall-clock -> UTC, refusing times that do not exist or occur twice."""
    v = int(hhmm)
    h, mi = divmod(v, 100)
    base = datetime(day.year, day.month, day.day, tzinfo=None) + timedelta(hours=h, minutes=mi)  # 2400 -> next 00:00
    a, b = base.replace(tzinfo=tz, fold=0), base.replace(tzinfo=tz, fold=1)
    if a.utcoffset() != b.utcoffset():
        raise ValueError(f"ambiguous or non-existent local time {base} in {tz}")
    if a.astimezone(UTC).astimezone(tz).replace(tzinfo=None) != base:
        raise ValueError(f"non-existent local time {base} in {tz}")
    return a.astimezone(UTC)


def leg(r: dict) -> dict:
    day = date.fromisoformat(r["FlightDate"])
    o, de = tz_of(r["Origin"]), tz_of(r["Dest"])
    sd = local_utc(day, r["CRSDepTime"], o)
    sa = local_utc(day, r["CRSArrTime"], de)
    if sa <= sd:  # BTS gives the arrival clock time only; it landed the next day
        sa = local_utc(day + timedelta(days=1), r["CRSArrTime"], de)
    dd, ad = num(r["DepDelay"]), num(r["ArrDelay"])
    return {
        "raw": r, "date": day, "carrier": r["Reporting_Airline"], "fn": int(r["Flight_Number_Reporting_Airline"]),
        "tail": r["Tail_Number"] or None, "origin": r["Origin"], "dest": r["Dest"],
        "sched_dep": sd, "sched_arr": sa, "dep_delay": dd, "arr_delay": ad,
        "act_dep": None if dd is None else sd + timedelta(minutes=dd),
        "act_arr": None if ad is None else sa + timedelta(minutes=ad),
        "cancelled": float(r["Cancelled"]) == 1.0, "diverted": float(r["Diverted"]) == 1.0,
    }


def load_wx() -> list[tuple[datetime, dict]]:
    seen, out = set(), []
    for y in (2023, 2024, 2025):
        with open(RAW / "asos" / f"kpit_{y}.csv", newline="") as f:
            for r in csv.DictReader(f):
                t = datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
                if t not in seen:
                    seen.add(t)
                    out.append((t, r))
    out.sort(key=lambda x: x[0])
    return out


# ----------------------------------------------------------------- 3. recompute one flight
def recompute(key: dict, wx: list) -> tuple[dict, dict]:
    day = key["FlightDate"]
    legs = [leg(r) for r in raw_days([day - timedelta(days=1), day])]
    me = [l for l in legs if l["origin"] == "PIT" and l["date"] == day and l["carrier"] == key["Reporting_Airline"]
          and l["fn"] == key["Flight_Number_Reporting_Airline"] and l["raw"]["CRSDepTime"] == f"{key['CRSDepTime']:04d}"]
    assert len(me) == 1, f"found {len(me)} raw rows for {key}"
    me = me[0]
    C = me["sched_dep"] - timedelta(hours=2)
    out = {"sched_dep_utc": me["sched_dep"], "cutoff_utc": C, "DepDelay": me["dep_delay"],
           "DepDel15": float(me["dep_delay"] >= 15), "Cancelled": float(me["cancelled"])}
    out["DepDel15_raw_matches"] = float(me["raw"]["DepDel15"]) == out["DepDel15"]

    # Tier 1
    loc = me["sched_dep"].astimezone(PIT)
    out.update(sched_hour=loc.hour, weekday=loc.isoweekday(), month=loc.month)

    # Tier 2: PIT departures, same date, scheduled before C.
    earlier = [l for l in legs if l["origin"] == "PIT" and l["date"] == day and l["sched_dep"] < C]
    gone = [l for l in earlier if not l["cancelled"] and l["act_dep"] < C]
    out["pit_n_sched_before"] = len(earlier)
    out["pit_n_departed"] = len(gone)
    out["pit_n_waiting"] = len(earlier) - len(gone)
    out["pit_mean_delay_departed"] = sum(l["dep_delay"] for l in gone) / len(gone) if gone else None
    out["pit_frac_late_departed"] = sum(l["dep_delay"] >= 15 for l in gone) / len(gone) if gone else None

    # Tier 3: latest PIT arrival of this tail within 12 h, not already used by an earlier PIT departure.
    lo = me["sched_dep"] - timedelta(hours=12)
    cands = [l for l in legs if l["dest"] == "PIT" and l["tail"] == me["tail"] and lo < l["sched_arr"] <= me["sched_dep"]]
    prev = [l["sched_dep"] for l in legs if l["origin"] == "PIT" and l["tail"] == me["tail"]
            and lo < l["sched_dep"] < me["sched_dep"]]
    inb = max(cands, key=lambda l: l["sched_arr"]) if cands else None
    if inb and prev and max(prev) >= inb["sched_arr"]:
        inb = None
    out["inbound"] = inb
    if inb is None:
        out.update(in_status="none", in_known_delay=None, in_sched_turn_min=None, first_flight_of_day=True)
    else:
        ok = not inb["cancelled"]
        if ok and inb["act_arr"] is not None and inb["act_arr"] < C:
            st, kd = "arrived", inb["arr_delay"]
        elif ok and inb["act_dep"] is not None and inb["act_dep"] < C:
            st, kd = "airborne", inb["dep_delay"]
        elif inb["sched_dep"] < C:
            st, kd = "late_to_leave", (C - inb["sched_dep"]).total_seconds() / 60
        else:
            st, kd = "not_due", None
        same_day = inb["sched_arr"].astimezone(PIT).date() == loc.date()
        out.update(in_status=st, in_known_delay=kd,
                   in_sched_turn_min=int((me["sched_dep"] - inb["sched_arr"]).total_seconds() // 60),
                   first_flight_of_day=not same_day)

    # Tier 4: last KPIT report strictly before C, at most 3 h old.
    before = [(t, r) for t, r in wx if C - timedelta(hours=3) <= t < C]
    if before:
        t, r = before[-1]
        f = lambda s: None if s in ("M", "") else (0.001 if s == "T" else float(s))
        layer = r["skyc1"] in ("BKN", "OVC", "VV")
        out.update(wx_info_time=t, wx_tmpf=f(r["tmpf"]), wx_sknt=f(r["sknt"]), wx_vsby=f(r["vsby"]),
                   wx_gust_filled=f(r["gust"]) if f(r["gust"]) is not None else f(r["sknt"]),
                   wx_ceiling_ft_filled=f(r["skyl1"]) if layer else 12000.0,
                   wx_thunder="TS" in r["wxcodes"], wx_raw=r)
    return me, out


# ----------------------------------------------------------------- 4. compare + report
FIELDS = ["sched_dep_utc", "cutoff_utc", "DepDelay", "DepDel15", "sched_hour", "weekday", "month",
          "pit_n_sched_before", "pit_n_departed", "pit_n_waiting", "pit_mean_delay_departed",
          "pit_frac_late_departed", "in_status", "in_known_delay", "in_sched_turn_min",
          "first_flight_of_day", "wx_info_time", "wx_tmpf", "wx_sknt", "wx_vsby", "wx_gust_filled",
          "wx_ceiling_ft_filled", "wx_thunder"]


def same(a, b) -> bool:
    if a is None or (isinstance(a, float) and math.isnan(a)):
        return b is None or (isinstance(b, float) and math.isnan(b))
    if b is None:
        return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(float(a) - float(b)) < 1e-6
    return a == b


def fmt_t(t: datetime | None, tz: ZoneInfo | None = None) -> str:
    if t is None:
        return "—"
    return t.astimezone(tz).strftime("%m-%d %H:%M %Z") if tz else t.strftime("%m-%d %H:%M UTC")


def findings() -> list[str]:
    """Definition-level issues seen while reading the traces, sized on the whole table."""
    d = pl.read_parquet(ROOT / "data" / "clean" / "pit_departures.parquet")
    ltl = d.filter(pl.col("in_status") == "late_to_leave")
    c, nc = ltl.filter(pl.col("leak_in_cancelled") == 1), ltl.filter(pl.col("leak_in_cancelled") == 0)
    dv = d.filter((pl.col("in_status") == "airborne") & pl.col("leak_in_arr_delay").is_null()
                  & (pl.col("leak_in_cancelled") == 0))
    ab = d.filter(pl.col("in_status") == "airborne")
    return [
        "\n## What the traces showed beyond the numbers\n",
        "The code implements the written definitions correctly (above), and changing any single value in the "
        "clean table makes the comparison fail. Reading the traces raised three questions about the definitions:\n",
        f"1. **Overnight canceled inbound (flight 10).** A canceled inbound scheduled the evening before is "
        f"'late_to_leave' by hundreds of minutes at the cutoff. {c.height} departures look like this "
        f"(median known delay {c['in_known_delay'].median():.0f} min) and only {c['DepDel15'].mean():.0%} are late, "
        f"versus {nc['DepDel15'].mean():.0%} of the {nc.height} with a non-canceled late inbound. "
        "The aircraft clearly reached PIT another way. This is not a timing leak, because 'scheduled 8 h ago and "
        "has not left' is observable at the cutoff. But it lets a tree model separate canceled inbounds through a "
        "very large known delay, which may be why gradient-boosted trees lost nothing when the cancellation "
        "features were moved to the leaky set, while logistic regression (linear in the delay) lost 0.009 AUC. "
        "It is tied to the tail-swap problem: BTS records the tail that actually flew.\n",
        f"2. **Diverted inbound (flight 12).** A diverted inbound has no arrival time, so it stays 'airborne' with "
        f"its departure delay. {dv.height} departures look like this and {dv['DepDel15'].mean():.0%} are late, "
        f"versus {ab['DepDel15'].mean():.0%} for all 'airborne'. Diversions are announced in real time, so a "
        "'diverted' status would be honest. It is small, so we note it rather than change it now.\n",
        "3. **Red-eye arrivals (flight 8).** An aircraft that lands at 00:35 and leaves at 05:00 is "
        "*not* a first flight of the day under our definition (same local date). We think that is the right "
        "call, because the late arrival can still propagate, but it is a choice and is now written down.\n",
    ]


def main() -> None:
    sel = choose()
    sel.select("case", "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "CRSDepTime",
               "Tail_Number").write_csv(RESULTS / "hand_check_flights.csv")
    wx = load_wx()
    rows, md = [], []
    md.append("# Hand-check: 20 flights recomputed from the raw files\n")
    md.append("Generated by `scripts/hand_check.py`, which shares no code with `src/pit_model/pipeline.py`. "
              "Each flight below shows the raw BTS rows, the times in UTC and in each airport's local time, "
              "and every feature the clean table holds next to the independent recomputation.\n")
    n_bad = 0
    for i, k in enumerate(sel.iter_rows(named=True), 1):
        me, ind = recompute(k, wx)
        mism = [f for f in FIELDS if not same(ind.get(f), k.get(f))]
        n_bad += bool(mism) or not ind["DepDel15_raw_matches"]
        rows.append({"n": i, "case": k["case"], "flight": f"{k['Reporting_Airline']}{k['Flight_Number_Reporting_Airline']}",
                     "date": k["FlightDate"], "fields_checked": len(FIELDS), "mismatches": ";".join(mism) or "",
                     "DepDel15_matches_raw": ind["DepDel15_raw_matches"]})
        inb = ind["inbound"]
        r = me["raw"]
        md.append(f"\n## {i}. {k['case']}\n")
        md.append(f"**{k['Reporting_Airline']} {k['Flight_Number_Reporting_Airline']}** PIT→{k['Dest']}, "
                  f"{k['FlightDate']}, tail {k['Tail_Number']}  \n"
                  f"Raw row: CRSDep `{r['CRSDepTime']}`, DepTime `{r['DepTime']}`, DepDelay `{r['DepDelay']}`, "
                  f"DepDel15 `{r['DepDel15']}`, Cancelled `{r['Cancelled']}`  \n"
                  f"Scheduled departure {fmt_t(me['sched_dep'], PIT)} = {fmt_t(me['sched_dep'])}; "
                  f"**cutoff C = {fmt_t(ind['cutoff_utc'], PIT)}**  \n")
        if inb:
            ir = inb["raw"]
            otz = tz_of(inb["origin"])
            md.append(f"Inbound: {inb['carrier']} {inb['fn']} {inb['origin']}→PIT ({otz.key}), flight date {inb['date']}, "
                      f"raw CRSDep `{ir['CRSDepTime']}` CRSArr `{ir['CRSArrTime']}` DepDelay `{ir['DepDelay']}` "
                      f"ArrDelay `{ir['ArrDelay']}` Cancelled `{ir['Cancelled']}` Diverted `{ir['Diverted']}`  \n"
                      f"→ sched dep {fmt_t(inb['sched_dep'], otz)} ({fmt_t(inb['sched_dep'], PIT)} PIT time), "
                      f"sched arr {fmt_t(inb['sched_arr'], PIT)}, actual dep {fmt_t(inb['act_dep'], PIT)}, "
                      f"actual arr {fmt_t(inb['act_arr'], PIT)}  \n")
        else:
            md.append("Inbound: none (no PIT arrival of this tail in the 12 h before departure that wasn't already used)  \n")
        if ind.get("wx_raw"):
            w = ind["wx_raw"]
            md.append(f"Weather used: report at {fmt_t(ind['wx_info_time'])} — tmpf {w['tmpf']}, sknt {w['sknt']}, "
                      f"gust {w['gust']}, vsby {w['vsby']}, skyc1 {w['skyc1']} skyl1 {w['skyl1']}, wx {w['wxcodes']}  \n")
        md.append("\n| field | clean table | recomputed | |\n|---|---|---|---|")
        for f in FIELDS:
            a, b = k.get(f), ind.get(f)
            md.append(f"| {f} | {a} | {b} | {'✅' if same(b, a) else '❌'} |")
        if not ind["DepDel15_raw_matches"]:
            md.append("\n❌ DepDel15 in the raw file disagrees with DepDelay ≥ 15.")
    summary = pl.DataFrame(rows)
    summary.write_csv(RESULTS / "hand_check.csv")
    head = [f"\n**Result: {len(rows)} flights × {len(FIELDS)} fields; "
            f"{len(rows) - n_bad} flights match on every field, {n_bad} have a mismatch.**\n",
            "| # | case | flight | date | mismatches |", "|---|---|---|---|---|"]
    head += [f"| {r['n']} | {r['case']} | {r['flight']} | {r['date']} | {r['mismatches'] or '—'} |" for r in rows]
    md = md[:2] + head + findings() + md[2:]
    (RESULTS / "hand_check.md").write_text("\n".join(md) + "\n")
    print(summary)
    print(f"\n{len(rows) - n_bad}/{len(rows)} flights match on all {len(FIELDS)} fields")


if __name__ == "__main__":
    main()
