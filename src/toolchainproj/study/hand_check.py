"""Adapted from teammate/Claude-assisted feature/full-pipeline-models@c5a8872.

Hand-check: recompute 20 required hard cases from the RAW files and compare to the clean table.

  uv run python -m toolchainproj.study.hand_check

The recomputation deliberately shares no code with toolchainproj.study.pipeline: raw BTS rows are read with
the csv module, local times are converted with zoneinfo, and every feature is rebuilt with plain
Python loops from its written definition (dataPipelineJustification.md). Flights are chosen to hit the
places where a pipeline usually breaks: DST days, other time zones (incl. Arizona, no DST),
red-eyes landing after midnight, canceled or diverted inbounds, cutoff boundaries, overnight
aircraft, weather fills. Writes results/study/hand_check.csv and results/study/hand_check.md.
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

from .provenance import ROOT, STUDY, RESULTS
import json
RAW = ROOT / "data" / "flights"
MANIFEST = STUDY / "clean" / "manifest.json"


def study_config():
    return json.loads(MANIFEST.read_text())["config"]

UTC = timezone.utc
PIT = ZoneInfo("America/New_York")
SEED = 7

# ----------------------------------------------------------------- 1. choose flights
def choose() -> pl.DataFrame:
    d = pl.read_parquet(STUDY / "clean" / "pit_departures.parquet")
    legs = pl.read_parquet(STUDY / "interim" / "pit_legs.parquet")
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
        ("Inbound from Pacific time, gate-departed at cutoff", (pl.col("in_tz") == "America/Los_Angeles") & (s == "gate_departed")),
        ("Inbound from Central time, gate-departed at cutoff", (pl.col("in_tz") == "America/Chicago") & (s == "gate_departed")),
        ("Red-eye inbound: left the day before, landed at PIT after midnight", (pl.col("in_date") < D) & pl.col("in_tz").is_in(["America/Los_Angeles", "America/Denver", "America/Phoenix"])),
        ("Late-night departure (23:xx local)", pl.col("sched_hour") == 23),
        ("Inbound canceled -> judged by schedule (not_observed_departed)", (pl.col("leak_in_cancelled") == 1) & (s == "not_observed_departed")),
        ("Inbound canceled, not due by cutoff (not_due)", (pl.col("leak_in_cancelled") == 1) & (s == "not_due")),
        ("Inbound diverted (no arrival delay recorded)", pl.col("in_diverted") == 1),
        ("Inbound late to leave (not canceled)", (pl.col("leak_in_cancelled") == 0) & (s == "not_observed_departed")),
        ("Inbound landed < 5 min before cutoff", (s == "arrived") & (mins_to_cut < 5)),
        ("Overnight aircraft: inbound landed previous evening (no same-day PIT inbound)", pl.col("no_same_day_pit_inbound") & (s != "none")),
        ("No inbound leg within 12 h", s == "none"),
        ("Earlier PIT flight canceled the same day (tier 2 'waiting')", pl.col("leak_pit_n_cancelled") >= 3),
        ("Weather report exactly at the cutoff minute (must use the previous one)", pl.col("cutoff_utc").is_in([t + timedelta(minutes=study_config()["weather_availability_lag_minutes_assumed"]) for t, _ in load_wx()])),
        ("Weather with real gust and a ceiling layer", pl.col("wx_gust").is_not_null() & pl.col("wx_ceiling_layer")),
        ("Ordinary afternoon flight, departed early (negative delay)", (pl.col("sched_hour").is_between(13, 17)) & (pl.col("DepDelay") < -5)),
    ]
    picked, used = [], set()
    for i, (label, cond) in enumerate(cases):
        pool = d.filter(cond).sort(["sched_dep_utc", "Reporting_Airline", "Flight_Number_Reporting_Airline"])
        pool = pool.sample(fraction=1., seed=SEED + i, shuffle=True)
        for r in pool.iter_rows(named=True):
            k = (r["FlightDate"], r["Reporting_Airline"], r["Flight_Number_Reporting_Airline"], r["sched_dep_utc"])
            if k not in used:
                used.add(k)
                picked.append({"case": label, **r})
                break
        else:
            print(f"!! no flight for case: {label}")
    if len(picked) != len(cases):
        raise ValueError(f"Hand-check coverage incomplete: {len(picked)}/{len(cases)} required cases; no pass recorded")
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
        with zipfile.ZipFile(RAW / f"On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{y}_{m}.zip") as z:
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
    selected = {tuple(pair) for pair in study_config()["months"]}
    for y, m in sorted({(d.year, d.month) for d in days}):
        if (y, m) not in selected:  # explicit study boundary, not a missing selected file
            continue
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
    elapsed = num(r["CRSElapsedTime"])
    sa = sd + timedelta(minutes=elapsed) if elapsed is not None else None
    if sa is not None:
        h, minute = divmod(int(r["CRSArrTime"]), 100)
        local = sa.astimezone(de)
        if (local.hour * 60 + local.minute) != (h * 60 + minute) % 1440:
            sa = None
    dd, ad = num(r["DepDelay"]), num(r["ArrDelay"])
    return {
        "raw": r, "date": day, "carrier": r["Reporting_Airline"], "fn": r["Flight_Number_Reporting_Airline"].strip(),
        "tail": r["Tail_Number"] or None, "origin": r["Origin"], "dest": r["Dest"],
        "sched_dep": sd, "sched_arr": sa, "dep_delay": dd, "arr_delay": ad,
        "act_dep": None if dd is None or not r["DepTime"].strip() else sd + timedelta(minutes=dd),
        "act_arr": None if ad is None or sa is None or not r["ArrTime"].strip() or float(r["Diverted"]) == 1 else sa + timedelta(minutes=ad),
        "cancelled": float(r["Cancelled"]) == 1.0, "diverted": float(r["Diverted"]) == 1.0,
    }


def load_wx() -> list[tuple[datetime, dict]]:
    seen, out, conflicts = {}, [], set()
    for y in sorted({y for y, _ in study_config()["months"]}):
        with open(ROOT / "data" / "weather" / f"kpit_{y}_layers4_v1.csv", newline="") as f:
            for r in csv.DictReader(f):
                t = datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
                if t in seen and seen[t] != r:
                    conflicts.add(t)
                if t not in seen:
                    seen[t] = r
                    out.append((t, r))
    out = [(t, r) for t, r in out if t not in conflicts]
    out.sort(key=lambda x: x[0])
    return out


# ----------------------------------------------------------------- 3. recompute one flight
def recompute(key: dict, wx: list) -> tuple[dict, dict]:
    day = key["FlightDate"]
    legs = [leg(r) for r in raw_days([day - timedelta(days=1), day])]
    me = [l for l in legs if l["origin"] == "PIT" and l["date"] == day and l["carrier"] == key["Reporting_Airline"]
          and l["fn"] == key["Flight_Number_Reporting_Airline"] and int(l["raw"]["CRSDepTime"]) == key["CRSDepTime"]]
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
    gone = [l for l in earlier if l["act_dep"] is not None and l["act_dep"] < C]
    out["pit_n_sched_before"] = len(earlier)
    out["pit_n_departed"] = len(gone)
    out["pit_n_waiting"] = len(earlier) - len(gone)
    out["pit_mean_delay_departed"] = sum(l["dep_delay"] for l in gone) / len(gone) if gone else None
    out["pit_frac_late_departed"] = sum(l["dep_delay"] >= 15 for l in gone) / len(gone) if gone else None

    # Tier 3: latest PIT arrival of this tail within 12 h, not already used by an earlier PIT departure.
    lo = me["sched_dep"] - timedelta(hours=12)
    cands = [l for l in legs if l["dest"] == "PIT" and me["tail"] is not None and l["tail"] == me["tail"] and l["sched_arr"] is not None and lo < l["sched_arr"] <= me["sched_dep"]]
    prev = [l["sched_dep"] for l in legs if l["origin"] == "PIT" and me["tail"] is not None and l["tail"] == me["tail"]
            and lo < l["sched_dep"] < me["sched_dep"]]
    inb = max(cands, key=lambda l: l["sched_arr"]) if cands else None
    if inb and prev and max(prev) >= inb["sched_arr"]:
        inb = None
    out["inbound"] = inb
    if inb is None:
        out.update(no_inbound_leg=True, in_status="none", in_known_delay=None, in_sched_turn_min=None, no_same_day_pit_inbound=True, in_elapsed_since_schedule_min=None, in_info_time=None)
    else:
        if inb["act_arr"] is not None and inb["act_arr"] < C:
            st, kd = "arrived", inb["arr_delay"]
        elif inb["act_dep"] is not None and inb["act_dep"] < C:
            st, kd = "gate_departed", inb["dep_delay"]
        elif inb["sched_dep"] < C:
            st, kd = "not_observed_departed", None
        else:
            st, kd = "not_due", None
        info = inb["act_arr"] if st == "arrived" else inb["act_dep"] if st == "gate_departed" else inb["sched_dep"] if st == "not_observed_departed" else None
        elapsed = (C - inb["sched_dep"]).total_seconds() / 60 if st == "not_observed_departed" else None
        same_day = inb["sched_arr"].astimezone(PIT).date() == loc.date()
        out.update(no_inbound_leg=False, in_status=st, in_known_delay=kd, in_info_time=info, in_elapsed_since_schedule_min=elapsed,
                   in_sched_turn_min=int((me["sched_dep"] - inb["sched_arr"]).total_seconds() // 60),
                   no_same_day_pit_inbound=not same_day)

    # Independent availability/freshness checks using configured assumed lag.
    lag = timedelta(minutes=study_config()["weather_availability_lag_minutes_assumed"])
    before = [(t, r) for t, r in wx if C - timedelta(hours=3) <= t and t + lag < C]
    wx_fields = ["wx_info_time", "wx_time", "wx_age_minutes", "wx_tmpf", "wx_dwpf", "wx_sknt", "wx_vsby",
                 "wx_gust", "wx_gust_filled", "wx_ceiling_ft_filled", "wx_thunder", "wx_p01i",
                 "wx_precip_trace", "wx_ceiling_unknown", "wx_ceiling_layer", "wx_snow", "wx_rain", "wx_fog_mist"]
    out.update({field: None for field in wx_fields})
    if before:
        t, r = before[-1]
        f = lambda s: None if s in ("M", "") else (0.001 if s == "T" else float(s))
        layers = [f(r[f"skyl{i}"]) for i in range(1, 5) if r[f"skyc{i}"] in ("BKN", "OVC", "VV")]
        reported = any(r[f"skyc{i}"] not in ("M", "") for i in range(1, 5))
        ceiling = None if not reported or None in layers else min(layers) if layers else 12000.0
        out.update(wx_info_time=t + lag, wx_time=t, wx_age_minutes=(C - t).total_seconds() / 60,
                   wx_tmpf=f(r["tmpf"]), wx_dwpf=f(r["dwpf"]), wx_p01i=f(r["p01i"]),
                   wx_precip_trace=r["p01i"] == "T", wx_gust=f(r["gust"]),
                   wx_ceiling_unknown=not reported or None in layers, wx_ceiling_layer=bool(layers),
                   wx_snow="SN" in r["wxcodes"] if r["wxcodes"] not in ("M", "") else None,
                   wx_rain=any(v in r["wxcodes"] for v in ["RA", "DZ"]) if r["wxcodes"] not in ("M", "") else None,
                   wx_fog_mist=any(v in r["wxcodes"] for v in ["FG", "BR"]) if r["wxcodes"] not in ("M", "") else None,
                   wx_sknt=f(r["sknt"]), wx_vsby=f(r["vsby"]),
                   wx_gust_filled=f(r["gust"]) if f(r["gust"]) is not None else f(r["sknt"]),
                   wx_ceiling_ft_filled=ceiling,
                   wx_thunder="TS" in r["wxcodes"] if r["wxcodes"] not in ("M", "") else None,
                   wx_raw=r)
    return me, out


# ----------------------------------------------------------------- 4. compare + report
FIELDS = ["sched_dep_utc", "cutoff_utc", "DepDelay", "DepDel15", "sched_hour", "weekday", "month",
          "pit_n_sched_before", "pit_n_departed", "pit_n_waiting", "pit_mean_delay_departed",
          "pit_frac_late_departed", "in_info_time", "in_elapsed_since_schedule_min", "no_inbound_leg", "in_status", "in_known_delay", "in_sched_turn_min",
          "no_same_day_pit_inbound", "wx_time", "wx_age_minutes", "wx_info_time", "wx_tmpf", "wx_sknt", "wx_vsby", "wx_gust_filled",
          "wx_ceiling_ft_filled", "wx_thunder", "wx_dwpf", "wx_p01i", "wx_precip_trace",
          "wx_gust", "wx_ceiling_unknown", "wx_ceiling_layer", "wx_snow", "wx_rain", "wx_fog_mist"]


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


def main() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    sel = choose()
    sel.select("case", "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "CRSDepTime",
               "Tail_Number").write_csv(RESULTS / "hand_check_flights.csv")
    wx = load_wx()
    rows, md = [], []
    md.append("# Hand-check: 20 flights recomputed from the raw files\n")
    md.append("Generated by `python -m toolchainproj.study.hand_check`, which shares no code with `toolchainproj.study.pipeline`. "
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
    md = md[:2] + head + md[2:]
    (RESULTS / "hand_check.md").write_text("\n".join(md) + "\n")
    print(summary)
    print(f"\n{len(rows) - n_bad}/{len(rows)} flights match on all {len(FIELDS)} fields")
    if n_bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
