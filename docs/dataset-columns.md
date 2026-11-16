# PIT departure table columns

`data/processed/pit_departures.parquet` has one row per **operated** PIT
departure (cancelled flights excluded, diverted flights included), sorted by
`UTC_CRSDepTime`. For a departure scheduled at T, the cutoff is C = T − 2 h. An
observed event (gate departure, arrival, weather report) is used only if it
happened before the deadline D = C − 10 min. Timetable facts are known in
advance. The 10-minute lag and 3-hour weather age are assumptions, recorded in
`manifest.json`.

Null counts below are from the 2023–2025 build (127,319 rows). Nothing is
scaled, imputed or encoded. Rule-based fills are separate `_filled` columns,
and the measured value is kept in the metadata.

## Keys and label

| Column | Type | Meaning |
|---|---|---|
| `FlightDate` | Date | BTS local service date |
| `Reporting_Airline`, `Flight_Number_Reporting_Airline` | String | Carrier and flight number (the flight number is an identifier, not a feature) |
| `Origin` | String | Departure airport (PIT) |
| `UTC_CRSDepTime` | Datetime UTC | Scheduled gate departure; the sort and fold key |
| `cutoff_utc` | Datetime UTC | Prediction time, `UTC_CRSDepTime − 2 h` |
| `label_known_utc` | Datetime UTC | Actual gate departure + 10 min: when the label became known. Drop training rows at or after the fold's test start |
| `dep_delay_minutes` | Float64 | **Label.** Signed departure delay in minutes (negative = early). Derive ≥ 15 or classes on the modelling side |

## Model inputs by tier

Tiers are cumulative (`FEATURE_TIERS` in `src/utils/constants.py`).

### t1 schedule

| Column | Type | Nulls | Meaning |
|---|---|---|---|
| `Reporting_Airline` | String | 0 | Carrier |
| `Dest` | String | 0 | Destination airport |
| `Distance` | Float64 | 0 | Miles |
| `sched_hour_local`, `weekday`, `month` | Int8 | 0 | Scheduled departure in PIT local time; Monday = 1 |
| `first_flight_of_day` | Boolean | 0 | No inbound leg of this aircraft scheduled to land at PIT earlier the same local day |
| `sched_departures_30m` | Int32 | 0 | Other PIT departures scheduled within ±30 min, **including flights cancelled later** |
| `sched_arrivals_30m` | Int32 | 0 | PIT arrivals scheduled within ±30 min, including flights cancelled later |

### t2 airport today

| Column | Type | Nulls | Meaning |
|---|---|---|---|
| `day_n_scheduled_before_cutoff` | Int32 | 0 | PIT departures the same local day scheduled before C, cancelled ones included |
| `day_n_departed` | Int32 | 0 | Of those, how many left the gate before D |
| `day_n_waiting` | Int32 | 0 | Scheduled before C but not observed departing by D (later cancellations count as waiting) |
| `day_mean_dep_delay_min`, `day_frac_late` | Float64 | 30,427 | Mean delay and share ≥ 15 min of the departed flights; null when none had departed |
| `recent_n_departed` | Int32 | 0 | PIT gate departures between T − 4 h and D |
| `recent_mean_dep_delay_min`, `recent_frac_late` | Float64 | 29,949 | Mean delay and share ≥ 15 min of those; null when there were none |

### t3 inbound aircraft

The inbound leg is the same tail's latest arrival at PIT scheduled before
this departure, within 12 h, and after the tail's previous PIT departure.
Cancelled inbound legs remain candidates. Tail assignments are the final
recorded ones, which is a retrospective assumption.

| Column | Type | Nulls | Meaning |
|---|---|---|---|
| `has_inbound` | Boolean | 0 | An inbound leg was matched |
| `in_status` | String | 0 | `arrived` (landed before D), `airborne` (left its origin gate before D), `overdue` (scheduled to leave before C, not observed leaving), `not_due`, `none` |
| `in_known_delay_min` | Float64 | 20,311 | Arrival delay if arrived; departure delay if airborne; C − scheduled departure if overdue; null otherwise |
| `in_sched_turnaround_min` | Float64 | 9,951 | Scheduled departure − inbound scheduled arrival; null with no inbound |

### t4 weather

The latest PIT report before D, used only if at most 3 h old at C.

| Column | Type | Nulls | Meaning |
|---|---|---|---|
| `wx_tmpf`, `wx_dwpf` | Float64 | 0 | Temperature and dew point, °F |
| `wx_sknt` | Float64 | 8 | Wind speed, knots |
| `wx_gust_filled` | Float64 | 8 | Gust, filled with wind speed when no gust was reported (raw: `wx_gust`) |
| `wx_vsby` | Float64 | 0 | Visibility, statute miles |
| `wx_p01i` | Float64 | 0 | Precipitation in inches; trace encoded as 0.001 |
| `wx_precip_trace` | Boolean | 0 | Trace precipitation reported |
| `wx_ceiling_ft_filled` | Float64 | 0 | Lowest broken, overcast or obscured (VV) layer over all four layers; 12,000 ft when none (the ASOS ceilometer limit). Raw: `wx_ceiling_ft` |
| `wx_ceiling_layer` | Boolean | 0 | A ceiling layer was reported |
| `wx_rain`, `wx_snow`, `wx_thunder`, `wx_fog_mist` | Boolean | 0 | From `wx_codes` (RA/DZ, SN, TS, FG/BR); false when the report had no weather group |
| `wx_runway_wind_angle_filled` | Float64 | 4,254 | Smallest angle between wind and an open runway axis; 0 in calm wind; null for variable wind. Raw: `wx_runway_wind_angle` |
| `wx_age_min` | Float64 | 0 | Minutes from the report to C |

## Leaky comparison columns

These ignore the cutoff on purpose. Use them only in the deliberately leaky
comparison.

| Column | Meaning |
|---|---|
| `leak_day_frac_late` | Share of the whole day's PIT departures ≥ 15 min late, this flight included |
| `leak_in_arr_delay_min` | The inbound leg's final arrival delay |
| `leak_day_n_cancelled_before_cutoff` | Same-day PIT departures scheduled before C that were cancelled at some point (BTS has no cancellation time) |
| `leak_in_cancelled` | The inbound leg was cancelled |

## Analysis metadata

Outcomes, identifiers and audit fields. Never use them as model inputs.

| Column(s) | Meaning |
|---|---|
| `Year`, `Month`, `DayofMonth`, `DayOfWeek` | BTS calendar fields (integers) |
| `Tail_Number` | Recorded aircraft registration |
| `CRSDepTime`, `CRSArrTime`, `DepTime`, `ArrTime`, `WheelsOff`, `WheelsOn` | Raw local HHMM clocks |
| `CRSElapsedTime`, `ActualElapsedTime`, `AirTime`, `TaxiOut`, `TaxiIn` | Minutes |
| `ArrDelay`, `CarrierDelay`, `WeatherDelay`, `NASDelay`, `SecurityDelay`, `LateAircraftDelay` | Minutes; delay causes are null when BTS reports none (not filled with zero) |
| `DepDel15` | BTS's own ≥ 15-minute flag; validated against `dep_delay_minutes` |
| `Cancelled`, `CancellationCode`, `Diverted` | Status (`Cancelled` is always false here) |
| `UTC_CRSArrTime`, `UTC_DepTime`, `UTC_ArrTime` | Scheduled arrival and actual times in UTC (actual = scheduled + delay) |
| `inconsistent_scheduled_arrival` | Published arrival clock disagrees with departure + scheduled elapsed time; arrival set null |
| `in_sched_arr_utc`, `in_event_utc` | Inbound scheduled arrival; time of the event behind `arrived`/`airborne` (checked to be before D) |
| `tail_swap_suspected` | Departed before its matched inbound arrived (6 rows) |
| `wx_valid_utc`, `wx_drct`, `wx_gust`, `wx_ceiling_ft`, `wx_ceiling_unknown`, `wx_codes`, `wx_codes_reported`, `wx_runway_wind_angle` | Matched report time and raw values behind the filled features |

See [BTS flight fields](bts-flight-fields.md) and [ASOS weather fields](asos-weather-fields.md)
for source definitions.
