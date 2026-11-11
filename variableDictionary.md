# Modelling variable dictionary

Implementation snapshot: 11 November 2026. This is the data-to-model handoff for
Team 17. It describes the current code, including its limitations; a column's
presence in Parquet does **not** make it an approved predictor.

## Start here: target, artifacts and feature selection

The implemented task is **binary probability classification for non-cancelled
PIT departures**, with `DepDel15 == 1` meaning gate departure **at least** 15
minutes late. `DepDelay` is actual minus scheduled **gate** departure in minutes;
negative values mean early departure. `CRSDepTime` is scheduled gate departure,
not an updated estimate or scheduled takeoff. `WheelsOff - CRSDepTime` includes
taxi-out and would define a different outcome. A populated departure label on
a cancelled record does not establish that the aircraft took off.

The meeting discussed regression, nationwide scope, and wheels-off definitions
without settling a replacement contract. This dictionary documents the existing
PIT classification contract; those alternatives are not implemented by this work.

| Artifact | Grain and purpose | Modelling use |
|---|---|---|
| `data/flights/processed/pit_departures_YYYY_MM.parquet` | One normalized non-cancelled PIT departure; 111 columns in verified January 2025 | Audit/source table, not a ready-made feature matrix |
| `data/flights/processed/pit_cancellations_YYYY_MM.parquet` | Same monthly schema, `Cancelled == 1`; populated labels retained | Context/audit only; excluded from classification targets |
| `data/study/interim/pit_legs.parquet` | Selected source legs with `Origin == PIT` or `Dest == PIT`, all statuses | Supplies airport context and experimental inbound matches |
| `data/study/clean/pit_departures.parquet` | One operated PIT target with source, derived, feature and audit columns; current constructed schema has 66 columns | Use the explicit feature lists below, not every non-label column |
| `data/study/clean/manifest.json` | Selected months, input/output hashes, code identity and timing assumptions | Read before training; evaluator checks published output hashes |
| `results/study/` | Predictions, metrics, audit reports, provenance and local MLflow records | Evaluation outputs, not future-flight input features |

Flight keys are explicit columns, not row positions. Study target uniqueness is
`(FlightDate, Reporting_Airline, Flight_Number_Reporting_Airline, sched_dep_utc)`.
The PIT-touching-leg key additionally includes `Origin` and `Dest`. Collisions
fail validation rather than being silently deduplicated. `Tail_Number` is not a
required identifier for a target row.

### Reading the T−2h column

Let **T** be this target flight's scheduled gate departure in UTC and **C = T−2h**.
The gate-event and weather joins require timestamps **strictly before C**;
an event or assumed availability exactly at C is excluded.

| Code | Can it be used at T−2h? |
|---|---|
| **S** | Schedule/lookup candidate, assuming the archived schedule/metadata represents information available at C. The archive has no schedule-vintage history proving this. Only allowlisted columns enter the current model. |
| **E** | Earlier-flight event proxy: included only through the specified aggregate with recorded event time < C. Historical publication latency is not established by BTS. |
| **I** | Retrospective inbound assumption: final tail assignments lack history at C. Excluded by default; opt-in experiment only, even when matched events precede C. |
| **W** | Weather availability assumption: observation + configured lag < C and observation age ≤180 minutes. Default lag is 10 minutes, not a verified publication delay. |
| **A** | Audit, join, filtering or evaluation metadata; not a current predictor. A field may be known but still excluded from the feature list. |
| **N** | Outcome or retrospective information; prohibited as an ordinary predictor for the target flight. Labelled leakage experiments are separate. |

**S/E/W are conditional eligibility rules, not proof of historical real-time
availability.** An own-flight outcome marked N may supply an earlier-flight
aggregate under E; it must not enter that target's feature vector directly.

### Exact implemented feature tiers

The lists in [`study/evaluate.py`](src/toolchainproj/study/evaluate.py) are the
executable allowlist. Tiers are cumulative:

| Tier | Added columns | Default? |
|---|---|---|
| `t1_schedule` | `sched_hour`, `Reporting_Airline`, `weekday`, `month`, `Dest`, `Distance` | Yes |
| `t2_pit_today` | `pit_n_sched_before`, `pit_n_departed`, `pit_mean_delay_departed`, `pit_frac_late_departed`, `pit_n_waiting` | Yes, adds to schedule |
| `t3_inbound` | `in_status`, `in_known_delay`, `in_sched_turn_min`, `no_inbound_leg`, `no_same_day_pit_inbound`, `in_elapsed_since_schedule_min` | Only with `--include-retrospective-inbound` |
| `t4_weather` | `wx_tmpf`, `wx_dwpf`, `wx_sknt`, `wx_gust_filled`, `wx_vsby`, `wx_ceiling_ft_filled`, `wx_p01i`, `wx_snow`, `wx_thunder`, `wx_rain`, `wx_fog_mist`, `wx_ceiling_layer`, `wx_ceiling_unknown`, `wx_precip_trace`, `wx_age_minutes` | Yes; called `t4_weather_without_inbound` when inbound is omitted |
| `t4_LEAKY` | `leak_day_frac_late`, `leak_in_arr_delay`, `leak_pit_n_cancelled`, `leak_in_cancelled` | Only with `--include-leaky`; deliberately invalid as an ordinary prediction experiment |

Default cumulative sizes are 6, 11 and 26 predictors. With inbound enabled they
are 6, 11, 17 and 32; adding the deliberately leaky tier adds four more.
`Origin` is fixed at PIT. Flight/tail IDs and timestamps are not automatically
features. Both supported classifiers use `predict_proba(... )[:, 1]`; reliability
and Brier score assess these outputs rather than assuming they are calibrated.

### Where to trace a transformation

| Implementation | Responsibility |
|---|---|
| [`loadData.py`](src/toolchainproj/loadData.py): `load_flight_month` | Read/cache one source month; select PIT origins; split target and cancellations |
| [`processData.py`](src/toolchainproj/processData.py): `normalize_flight_data` | Monthly schema, null/type rules, padded clocks and PIT UTC schedule/cutoff |
| [`study/pipeline.py`](src/toolchainproj/study/pipeline.py): `extract_legs`, `add_utc_times` | Study source selection/casts, airport zones and UTC event derivation |
| [`study/pipeline.py`](src/toolchainproj/study/pipeline.py): `normalize_weather`, `build` | Weather source rules, context/inbound features and cutoff joins |
| [`study/checks.py`](src/toolchainproj/study/checks.py): `check_legs`, `check_departures` | Study schema, key, label and timestamp gates |
| [`study/evaluate.py`](src/toolchainproj/study/evaluate.py): `feature_sets`, `load`, `run_fold`, `make_lr`, `make_hgb` | Feature selection, model-side conversion and training-fold preprocessing |

## Missing values: source cleaning versus fitted preprocessing

| Stage or situation | Implemented handling |
|---|---|
| Raw BTS CSV | Read strings to preserve identifiers; trim whitespace; blank cells become null. Monthly normalizer drops unnamed columns only when entirely empty; named empty columns remain. |
| Invalid populated values | Strict numeric/date parsing, finite-measurement checks and schema constraints stop processing. Invalid values are not silently replaced by null. Validation differs by artifact as noted below. |
| Missing target/eligibility | Missing `Cancelled` is invalid. Non-cancelled targets need binary `DepDel15`; study also requires finite, populated `DepDelay` consistent with the label. Never impute labels or cancellation status. |
| Cancellation with or without a label | Retain in the cancellation/context data; exclude from target by `Cancelled == 1`, independently of label presence. |
| Missing feature measurement | Preserve null in Parquet unless a specific source rule below applies. A validated handoff is not a promise that every feature is populated. |
| Logistic regression numeric features | Within each training fold, median imputation + missing indicators + `StandardScaler`; apply the fitted transformer to its test month. `keep_empty_features=True` retains an all-missing training feature with a zero fill. Indicators are created for columns missing during fitting. Numeric/boolean features follow this branch; an imputed boolean-derived value need not remain 0/1. |
| Logistic regression categories | `Reporting_Airline`, `Dest`, `sched_hour`, `weekday`, `month`, `in_status` are treated as categories. Training-only one-hot encoding, `min_frequency=20`; unseen test categories use the learned infrequent bucket when present, otherwise all-zero encoding. |
| Category null representation | Loader uses `astype(str)` without an explicit categorical imputer. In the current pandas 3.1.1 environment, a probe preserves a null as missing (`NaN` in the string dtype), rather than making a literal `"None"` category. Main-pipeline carrier/calendar fields are required/derived; inbound absence is explicitly `none`. LR's encoder can learn a missing category when present in training; otherwise its unknown-category rule applies. HGB preserves missing categories. Do not rely on an invented universal missing token. |
| Boosted trees | No median fill/scaling; numeric missingness is handled by HGB. Category levels are learned from training rows; unseen test categories become missing. |
| Boolean model input | Populated pandas boolean columns are converted to numeric 0/1 by the loader. Nullable booleans can retain nulls/object representation on conversion; they still enter numeric estimator handling. |
| Baseline | Training hour × carrier delay rate; missing combinations fall back to training carrier rate, then training overall rate. This is an unseen-group fallback, not filling raw labels. |

The data team owns the documented transformations and preprocessing contract;
learned imputation/encoding/scaling must still be fitted on each training fold.
Do not fill the complete 2023–2025 dataset before the temporal split. Missingness
indicators describe missing measurements, not known weather or flight outcomes.

## Study source fields: all 18 selected BTS variables

Unless noted otherwise, nulls are retained after trimming and strict casting.
Types below describe the **study** artifact. Its flags are Float64 constrained
to 0/1; the monthly artifact uses Int8. Study HHMM values are Int64, while monthly
HHMM values are validated, zero-padded strings. Neither representation makes
HHMM suitable for numerical subtraction.

| Variable | Type / units | Meaning and processing | Missing/validation policy | T−2h / model role |
|---|---|---|---|---|
| `FlightDate` | Date | Original BTS local reporting date, strictly parsed; checked against requested source month | Required; never filled | A: key/splits. Not the UTC date or necessarily rolled-over departure date |
| `Reporting_Airline` | String | Reporting carrier code; preserve as category | Required by leg schema | S: schedule feature; categorical |
| `Flight_Number_Reporting_Airline` | String | Flight identifier; preserve leading zeroes | Required by leg schema | A: key, not predictor |
| `Tail_Number` | String | Final recorded aircraft registration | Null retained; prevents matching an inbound | I: matching only, not a direct feature |
| `Origin` | String | Origin airport code; PIT for target rows | Must resolve timezone during timestamp construction; target must equal PIT | A: selection/context; constant for targets |
| `Dest` | String | Destination airport code | Must resolve timezone during timestamp construction; not imputed | S: schedule feature; categorical |
| `CRSDepTime` | Int64 / local HHMM | Scheduled gate departure; convert through origin date/timezone, with 2400 rolling into next local day | Required; scheduled HHMM constrained to valid clock values/2400; DST gap/fold fails | S: source of derived schedule features, not selected directly |
| `CRSArrTime` | Int64 / destination-local HHMM | Scheduled gate arrival clock; audits the arrival reconstructed from elapsed duration | Required and scheduled HHMM validated | S: schedule audit input, not selected directly |
| `CRSElapsedTime` | Float64 / minutes | Scheduled gate-to-gate duration; add to UTC departure to derive scheduled arrival | Required, finite, >0 | S: timing input, not selected directly |
| `Distance` | Float64 / statute miles | BTS route distance; strict numeric conversion, no scaling in source stage | Null retained; populated values finite; LR/HGB policy above | S: numeric schedule feature |
| `DepTime` | Int64 / local HHMM | Actual gate-departure clock; presence enables actual-departure reconstruction from schedule + delay | Null retained. Study casts actual HHMM to integer but does not apply the scheduled-HHMM Pandera check to it; monthly normalizer does validate raw HHMM | N: own outcome; E only through past gate-event aggregates |
| `DepDelay` | Float64 / minutes | Signed gate delay; no clipping or filling. Used with schedule to reconstruct actual departure | Required for operated study targets; populated numeric values finite | N: label audit / possible future regression target, never own-flight X; E in earlier-flight aggregate |
| `DepDel15` | Float64 / binary | Classification label, 1 iff `DepDelay >= 15` | Required and binary for operated targets; study checks agreement with delay; cancelled nulls allowed before target filtering | N: **y only**, not X |
| `ArrTime` | Int64 / destination-local HHMM | Actual gate-arrival clock; presence enables reconstruction | Null retained; same study actual-HHMM validation limit as `DepTime` | N: own outcome; only matched inbound event logic can use a prior arrival under I |
| `ArrDelay` | Float64 / minutes | Signed arrival delay; scheduled arrival + this value gives actual arrival when permitted | Null retained; finite when populated | N: own outcome; I only when matched inbound arrival is before C |
| `Cancelled` | Float64 / binary | Final cancellation status; separates target and context populations | Required, 0/1; final study target must be 0 | N: retrospective eligibility/filter, not X or known cancellation at C |
| `CancellationCode` | String | BTS final reason: A carrier, B weather, C NAS, D security | Blank remains null; current code does not enforce this reason-code enum or fill it | N: audit only |
| `Diverted` | Float64 / binary | Final diversion status; study suppresses reconstructed actual arrival when 1 | Required, 0/1; not a target-exclusion rule | N: outcome/audit. Its use in inbound arrival reconstruction is part of the retrospective inbound assumption |

## Derived times and audit fields

Study timestamps currently use `Datetime("us", timezone)`; UTC is the join
standard. Airport zones come from `airportsdata` IATA lookups, ICAO `K` fallback,
then the PBI manual fallback. Unknown zones stop construction.

| Variable | Type / units | Derivation | Missing/validation policy | T−2h / model role |
|---|---|---|---|---|
| `origin_tz` | String / IANA zone | Lookup from `Origin` | Unknown airport timezone fails | S/A: timestamp construction, not X |
| `dest_tz` | String / IANA zone | Lookup from `Dest` | Unknown airport timezone fails | S/A: arrival audit, not X |
| `sched_dep_utc` | UTC timestamp | `FlightDate` + origin-local scheduled HHMM, then convert to UTC; 2400 handled locally first | Required; ambiguous/nonexistent departure clocks fail | S/A: joins and C, not directly X |
| `sched_arr_utc` | UTC timestamp | `sched_dep_utc + CRSElapsedTime`; compare destination HHMM with `CRSArrTime` modulo 2400 | Clock mismatch → null; target row retained, cannot feed an inbound arrival candidate. Populated arrival must follow departure | S/A: context matching; not directly X |
| `arrival_clock_mismatch` | Boolean | Reconstructed destination-local arrival clock disagrees with source scheduled clock | Computed flag; no statistical fill | A: audit, excluded from X |
| `act_dep_utc` | UTC timestamp | `sched_dep_utc + DepDelay` when `DepTime` is present; avoids HHMM midnight subtraction | Null if clock or delay is missing; final cancellation does not erase it | N: own outcome; E/I only through eligible other-flight features |
| `act_arr_utc` | UTC timestamp | `sched_arr_utc + ArrDelay` when `ArrTime` exists and `Diverted == 0` | Null for missing inputs, inconsistent scheduled arrival or diverted flight; final cancellation does not gate it | N: own outcome; I for eligible matched inbound arrival |
| `cutoff_utc` | UTC timestamp | `sched_dep_utc - 2 elapsed hours` | Required; exact arithmetic checked | S/A: eligibility boundary, not X |
| `sched_dep_local` | America/New_York timestamp | Target's UTC schedule converted to PIT local zone | Derived from required schedule | S/A: calendar extraction, not directly X |

For own-flight actual timestamps, the dictionary's N rule applies even when the
column exists on every row. Converting a future outcome to UTC does not make it
available earlier.

## Schedule and evaluation calendar variables

| Variable | Type / units | Derivation | Missing handling | T−2h / model role |
|---|---|---|---|---|
| `sched_hour` | Int8 / 0–23 | Hour of `sched_dep_local` | Derived; no fill | S: categorical schedule feature |
| `weekday` | Int8 / 1–7 | Local scheduled ISO weekday, Monday=1 | Derived; no fill | S: categorical schedule feature |
| `month` | Int8 / 1–12 | Month of local scheduled departure | Derived; no fill | S: categorical schedule feature |
| `ym` | String / YYYY-MM | Formatted original `FlightDate` | Required reporting date; no fill | A: expanding monthly split, not X |

`month` and `weekday` come from the rolled-over local scheduled departure;
monthly source `Month` and `DayOfWeek` come from the original reporting record.
They can differ for 2400 records. `ym` intentionally follows the reporting date,
not UTC date. Preserve case: `Month` and `month` are different columns.

## PIT conditions before the cutoff

For target d, select other source rows o with `Origin == PIT`, **the same BTS
`FlightDate` as d**, and `o.sched_dep_utc < C`. This is a reporting-date subset,
usually the same local day; it is not a rolling 24-hour history or a complete
queue across midnight. A gate departure counts only when `o.act_dep_utc < C`.
Final cancellation status never removes a previously recorded gate event.

| Variable | Type / units | Derivation | Missing/zero handling | T−2h / model role |
|---|---|---|---|---|
| `pit_n_sched_before` | Int64 / flights | Count scheduled departures in the subset above | 0 if no eligible schedule rows; not null | S: T2 count |
| `pit_n_departed` | Int64 / flights | Subset count with recorded gate departure < C | 0 if no such past events | E: T2 count; gate departures, not takeoffs |
| `pit_mean_delay_departed` | Float64 / minutes | Average signed `DepDelay` of counted past gate departures | Null if no contributing delay; do not call this zero delay. LR/HGB missing policy applies | E: T2 numeric |
| `pit_frac_late_departed` | Float64 / 0–1 | Average indicator `DepDelay >= 15` among counted past gate departures | Null if no contributing delay; 0 means actual observed fraction zero | E: T2 numeric |
| `pit_n_waiting` | Int64 / flights | `pit_n_sched_before - pit_n_departed` | Includes missing/later gate events, including eventual cancellations; 0 is a valid count | E: T2 backlog proxy, not a measured runway queue or known cancellations |

## Experimental inbound variables

Match the final recorded tail to the latest PIT arrival scheduled in
`(T−12h, T]`. Reject a match if that tail has a previous PIT departure within the
lookback at or after the candidate arrival. Matching uses schedule and final
registration, not a confirmed aircraft assignment as of C. No pre-period buffer
is automatically loaded; missing history can produce no match.

All rows in this table have **I** eligibility and are excluded by default.
Enable predictor rows only with `--include-retrospective-inbound`.

| Variable | Type / units | Derivation | Missing handling | Current role |
|---|---|---|---|---|
| `in_status` | String / enum | `arrived` if matched actual gate arrival < C; else `gate_departed` if actual gate departure < C; else `not_observed_departed` if scheduled departure < C; else `not_due` | No match → `none`. Precedence follows this order; final cancellation does not gate status | T3 categorical. Gate-departed does not establish airborne status |
| `in_known_delay` | Float64 / minutes | Matched arrival delay when status arrived; matched departure delay when gate-departed | Null for `none`, `not_due`, `not_observed_departed`, or missing event measurement; LR/HGB policy applies | T3 numeric; not a delay announcement feed |
| `in_elapsed_since_schedule_min` | Float64 / minutes | Whole elapsed minutes `C - inbound scheduled departure` only for `not_observed_departed` | Null for other statuses; not replaced by zero | T3 numeric; elapsed time is not a confirmed delay/cancellation |
| `in_info_time` | UTC timestamp | Arrival event for arrived, departure event for gate-departed, scheduled departure for not-observed; otherwise null | Populated values must be < C; null otherwise | Audit/check only; a schedule timestamp does not prove availability of a live absence status |
| `in_sched_turn_min` | Int64 / minutes | Whole minutes `T - matched scheduled arrival` | Null when no match | T3 numeric; scheduled rather than realized turnaround |
| `in_same_day` | Boolean | Matched scheduled arrival's PIT local date equals target local scheduled date | Null when no match | Intermediate audit, not directly X |
| `no_inbound_leg` | Boolean | Whether the match/status was absent before filling status with `none` | True for no match, including missing tail/history; false otherwise | T3 feature; missing matching data is not proof of no physical inbound |
| `no_same_day_pit_inbound` | Boolean | Negation of `in_same_day.fill_null(False)` | True when no match or matched arrival is on another local date | T3 feature; does not establish the aircraft's first flight of the day |

## Weather source fields and report selection

Source: KPIT ASOS reports via Iowa Environmental Mesonet, request types 3 and 4,
UTC timestamps, four sky layers. Cache identity is `kpit_YEAR_layers4_v1.csv`
with URL/checksum sidecar. BTS flight archives and IEM reports are public archive
inputs, not historical live-feed availability logs.

Trim weather strings; blanks and `M` become null. Require station `PIT` or `KPIT`,
a valid UTC observation time, recognized sky codes, finite numeric values, and
nonnegative wind, visibility, precipitation and sky heights. Equivalent selected
reports may collapse; conflicting values at one observation timestamp fail by default. Production
acquisition/loading supplies an explicit conflict-report path, exports every
conflicting row, and excludes that entire timestamp; raw reports are retained.
There is no silent first-report selection or statistical filling at this stage.

| Source variable | Processing and meaning | Missing handling / T−2h role |
|---|---|---|
| `station` | Validate PIT/KPIT; not retained as a feature column | Missing/other station fails; A: source identity |
| `valid` | Parse `%Y-%m-%d %H:%M`, attach UTC → `wx_time` | Missing/invalid fails; W: observation eligibility, not publication time |
| `tmpf` | Dry-bulb temperature in °F → `wx_tmpf` Float64 | Null retained; W when matched |
| `dwpf` | Dewpoint in °F → `wx_dwpf` Float64 | Null retained; W when matched |
| `sknt` | Sustained wind in knots → `wx_sknt` Float64 | Null retained; W when matched |
| `gust` | Gust in knots → `wx_gust` Float64; also supplies filled gust feature | Null retained in raw-derived gust; W when matched |
| `vsby` | Visibility in statute miles → `wx_vsby` Float64 | Null retained; W when matched |
| `p01i` | Reported one-hour precipitation in inches → `wx_p01i`; trace `T` encoded as 0.001 plus flag | Null retained. 0.001 is an explicit trace encoding, not an exact measurement; W when matched |
| `skyc1`, `skyc2`, `skyc3`, `skyc4` | Layer codes; accepted FEW/SCT/BKN/OVC/VV/CLR/SKC/NSC/NCD; used for ceiling derivation | Null retained; unknown non-null code fails; W when matched |
| `skyl1`, `skyl2`, `skyl3`, `skyl4` | Corresponding layer heights in feet AGL; strict Float64 | Null retained; negative height fails; W when matched |
| `wxcodes` | Significant-weather text; substring rules below derive flags | Missing stays null for phenomenon flags; W when matched |

Select the latest report with `wx_info_time = wx_time + configured lag < C`.
Require `C - wx_time <= 180 minutes`. Default lag=10 minutes. No eligible report
or a stale report makes **every matched weather field null**, including flags and
timestamps. A report at 12:50 with lag10 is excluded at C=13:00; 12:49 is eligible.
No observed weather after C or forward hour/day summary may enter a feature.

## Matched weather columns: all 18 outputs

All rows have **W** eligibility. T4 columns enter the current feature allowlist;
audit columns do not. Missing matched measurements follow the LR/HGB policy.

| Variable | Type / units | Derivation / processing | Missing and special cases | Current role |
|---|---|---|---|---|
| `wx_time` | UTC timestamp | Original observation instant | Null without an eligible fresh report | Audit, not X |
| `wx_info_time` | UTC timestamp | Observation + configured assumed lag | Null without eligible report; populated value < C | Audit, not X; assumed availability |
| `wx_age_minutes` | Float64 / minutes | `(C - wx_time)` in seconds divided by 60 | Null without report; populated age 0–180 | T4 numeric |
| `wx_tmpf` | Float64 / °F | Strict `tmpf` conversion | Null retained | T4 numeric |
| `wx_dwpf` | Float64 / °F | Strict `dwpf` conversion | Null retained | T4 numeric |
| `wx_sknt` | Float64 / knots | Strict `sknt` conversion | Null retained | T4 numeric |
| `wx_gust` | Float64 / knots | Strict original gust conversion | Null retained; no source fill here | Audit; excluded from X in favor of filled version |
| `wx_gust_filled` | Float64 / knots | Gust if present, otherwise sustained wind | Null if both missing; fallback is an explicit source rule, not learned imputation | T4 numeric |
| `wx_vsby` | Float64 / statute miles | Strict `vsby` conversion | Null retained | T4 numeric |
| `wx_p01i` | Float64 / inches | Numeric precipitation with trace encoding above | Null retained; genuine reported zero stays zero | T4 numeric |
| `wx_precip_trace` | Boolean | Whether raw `p01i == T` | Within a matched report, missing precipitation gives false (no trace marker), not evidence of zero rain; no matched report gives null | T4 feature |
| `wx_ceiling_layer` | Boolean | Any of four codes is BKN, OVC or VV | Within report, missing codes contribute false; false alone does not establish known clear sky. No report → null | T4 feature; interpret with unknown flag |
| `wx_ceiling_unknown` | Boolean | All sky codes missing, or any ceiling layer has missing height | True in those cases; no matched report → null | T4 feature |
| `wx_ceiling_ft_filled` | Float64 / feet AGL | Lowest BKN/OVC/VV height across all four layers | Null when unknown; reported sky with no ceiling layer → 12000 proxy. This is not a cap: an actual higher reported ceiling is retained | T4 numeric |
| `wx_snow` | Boolean | `wxcodes` contains `SN` | Null if codes/report missing; false if populated codes do not match | T4 feature |
| `wx_thunder` | Boolean | `wxcodes` contains `TS` | Same null rule | T4 feature |
| `wx_rain` | Boolean | `wxcodes` contains `RA` or `DZ` | Same null rule | T4 feature |
| `wx_fog_mist` | Boolean | `wxcodes` contains `FG` or `BR` | Same null rule | T4 feature |

Example: FEW at 800 feet followed by BKN at 1500 gives a ceiling of **1500**,
not 800 or 12000. All sky missing gives null ceiling + unknown=true. Missing
height on any BKN/OVC/VV layer also produces unknown under the current rule.
Weather flags are code-pattern features, not independently validated weather
classifications. Real archive coverage and publication latency still need review.

## Deliberately leaky and exploratory variables

All rows have **N** eligibility as ordinary predictors. The four `leak_` columns
are present for audits but enter model X only with `--include-leaky`.

| Variable | Type / units | Processing | Missing handling / reason excluded |
|---|---|---|---|
| `leak_pit_n_cancelled` | Int64 / flights | Final cancelled count in the same reporting-date, scheduled-before-C PIT subset | 0 when none. Scheduled-before does not establish announcement-before-C |
| `leak_day_frac_late` | Float64 / 0–1 | Full reporting day's operated PIT departure fraction with `DepDelay >= 15` | SQL skips null delays; null if no contributing rows. Includes outcomes after C and the target itself |
| `leak_in_arr_delay` | Float64 / minutes | Final arrival delay of the retrospectively matched inbound, regardless of cutoff | Null if no match/measurement. Arrival may happen after C |
| `leak_in_cancelled` | Float64 / binary | Final cancellation flag of the matched inbound | Null if no match. Cancellation announcement time unknown |
| `retrospective_same_day_prior_cancellations` | Int64 / flights | Separate helper counts final cancellations scheduled < C on target's rolled-over PIT local scheduled date | 0 if none; returned in memory, not added by normal monthly/study writers. Uses local scheduled date, unlike study SQL's reporting-date subset; they can differ at 2400. No cancellation publication timestamp |

## Additional columns in the monthly audit files

The 18 study source fields above also exist in the monthly files. Differences:
`FlightDate` is naive `Datetime("us")` at reporting-date midnight; `Cancelled`,
`Diverted`, `DepDel15` are Int8; all seven principal raw clock fields are validated
four-character HHMM strings (2400 allowed). Source IDs stay strings. Monthly
normalization does **not** derive actual event UTC timestamps or arrival UTC.
The study re-reads the raw nationwide CSV, not these PIT-origin-only Parquet files.

The following rows cover the remaining January monthly columns. Listed fields
share the stated processing/missing rule; no listed field is a current model
predictor. S marks candidates that could be added deliberately, not permission
to bypass `feature_sets()`.

| Variables | Meaning / monthly dtype and processing | Missing handling | T−2h / current role |
|---|---|---|---|
| `Year`, `Quarter`, `Month`, `DayofMonth`, `DayOfWeek` | Original reporting calendar components; Int64, integer/finite check before cast | Null retained; not cross-validated against `FlightDate` by these generic casts | S/A: metadata, not current features; use documented derived calendar for current models |
| `DOT_ID_Reporting_Airline`, `IATA_CODE_Reporting_Airline` | Alternative carrier identifiers; String, no numerical magnitude implied | Blank → null; otherwise preserve | S/A: lookup categories, not current features |
| `OriginAirportID`, `OriginAirportSeqID`, `OriginCityMarketID` | Origin airport, time-specific airport sequence and city-market IDs; String | Blank → null | S/A: lookup metadata |
| `DestAirportID`, `DestAirportSeqID`, `DestCityMarketID` | Destination counterparts; String | Blank → null | S/A: lookup metadata |
| `OriginCityName`, `OriginState`, `OriginStateFips`, `OriginStateName`, `OriginWac` | Origin geography / codes; String | Blank → null | S/A: lookup metadata |
| `DestCityName`, `DestState`, `DestStateFips`, `DestStateName`, `DestWac` | Destination geography / codes; String | Blank → null | S/A: lookup metadata |
| `DepTimeBlk`, `ArrTimeBlk` | Scheduled departure/arrival clock blocks; String, not decimal time | Blank → null | S/A: schedule candidates, not current X |
| `DepDelayMinutes`, `ArrDelayMinutes` | BTS nonnegative delay quantities, in minutes; strict finite Float64. Code preserves supplied values, rather than recalculating/clipping them | Blank → null; no automatic fill or extra nonnegative constraint in monthly normalizer | N: final outcomes |
| `DepartureDelayGroups`, `ArrivalDelayGroups` | BTS outcome delay bins; Int64 after integral-value validation | Blank → null | N: encoding an outcome still leaks |
| `ArrDel15` | Final arrival ≥15-minute delay indicator; Int8, binary check | Blank → null; not the current target | N: own arrival outcome |
| `TaxiOut`, `TaxiIn` | Actual ground-movement durations in minutes; finite Float64 | Blank → null; never filled with zero | N: own-flight realized duration, not known before departure |
| `WheelsOff`, `WheelsOn` | Actual takeoff/landing local clocks; validated padded HHMM String | Blank → null; no UTC event derivation in monthly normalizer | N: own-flight outcomes. Earlier-flight taxi/runway features are not implemented by the study |
| `ActualElapsedTime`, `AirTime` | Actual gate-to-gate / airborne durations in minutes; finite Float64 | Blank → null | N: final outcomes |
| `Flights` | Source record's flight-count value; integral Int64 | Blank → null, not defaulted to 1 | A: reporting metadata, not X |
| `DistanceGroup` | BTS route-distance group; integral Int64 | Blank → null | S/A: schedule-related candidate, not current X |
| `CarrierDelay`, `WeatherDelay`, `NASDelay`, `SecurityDelay`, `LateAircraftDelay` | Final attributed arrival-delay minutes by cause; finite Float64 | Conditional blanks remain null, not automatically zero | N: post-outcome reason attribution, not an advance weather/aircraft feature |
| `FirstDepTime` | Conditional actual first gate-departure clock in gate-return reporting; validated HHMM String | Blank → null; not a schedule substitute | N: actual event |
| `TotalAddGTime`, `LongestAddGTime` | Reported total/longest additional gate-away ground time in minutes; finite Float64 | Conditional blanks remain null | N: realized operations |
| `DivAirportLandings` | Number of diversion airport landings; integral Int64 | Conditional blank → null | N: outcome count |
| `DivReachedDest` | Whether diverted flight eventually reached destination; Int8, binary check | Conditional blank → null | N: outcome flag |
| `DivActualElapsedTime`, `DivArrDelay`, `DivDistance` | Diversion-related actual elapsed minutes, arrival-delay minutes and distance in miles; finite Float64 | Conditional blanks remain null | N: diversion outcomes |
| `Div1Airport`, `Div2Airport`, `Div3Airport`, `Div4Airport`, `Div5Airport` | Codes for up to five diversion airports; String | Unused slots remain null | N: realized diversion route |
| `Div1AirportID`, `Div2AirportID`, `Div3AirportID`, `Div4AirportID`, `Div5AirportID` | Diversion airport identifiers; String | Unused slots remain null | N: realized diversion route |
| `Div1AirportSeqID`, `Div2AirportSeqID`, `Div3AirportSeqID`, `Div4AirportSeqID`, `Div5AirportSeqID` | Diversion airport sequence identifiers; String | Unused slots remain null | N: realized diversion route |
| `Div1WheelsOn`, `Div2WheelsOn`, `Div3WheelsOn`, `Div4WheelsOn`, `Div5WheelsOn` | Diversion landing clocks; validated padded HHMM String | Unused slots remain null | N: actual events |
| `Div1WheelsOff`, `Div2WheelsOff`, `Div3WheelsOff`, `Div4WheelsOff`, `Div5WheelsOff` | Diversion takeoff clocks; validated padded HHMM String | Unused slots remain null | N: actual events |
| `Div1TotalGTime`, `Div2TotalGTime`, `Div3TotalGTime`, `Div4TotalGTime`, `Div5TotalGTime` | Total diversion-airport ground minutes per slot; finite Float64 | Unused slots remain null | N: realized durations |
| `Div1LongestGTime`, `Div2LongestGTime`, `Div3LongestGTime`, `Div4LongestGTime`, `Div5LongestGTime` | Longest diversion-airport ground interval per slot, minutes; finite Float64 | Unused slots remain null | N: realized durations |
| `Div1TailNum`, `Div2TailNum`, `Div3TailNum`, `Div4TailNum`, `Div5TailNum` | Recorded aircraft registration at diversion slots; String | Unused slots remain null | N: final aircraft history, not assignment at C |
| `scheduled_departure_utc` | UTC Datetime(ns); monthly alias in meaning for study `sched_dep_utc` | Required date/HHMM, PIT-only timezone conversion; DST ambiguity/gap fails | S/A: join/cutoff input, not directly X |
| `prediction_cutoff_utc` | UTC Datetime(ns); monthly `scheduled_departure_utc - 2h`, analogous to study `cutoff_utc` | Derived from required schedule | S/A: cutoff, not directly X |

These generic monthly casts do not constitute a complete BTS semantic schema.
Future source columns retained as strings remain **unreviewed audit fields**, not
automatically eligible predictors. Preserve nulls on diversion/cancellation
columns even if they are completely empty in a particular month.

## Evaluation-only columns and outputs

These are created by the evaluator, not additional saved study predictors.

| Variable | Processing / missing policy | Role / T−2h decision |
|---|---|---|
| `y` | `DepDel15.astype(int)` after study validation; no missing allowed | N: true label; never X |
| `morning` | `sched_hour < 9`; uses PIT local schedule | S/A: reporting subgroup, not current X |
| `baseline` | Training hour × carrier rate with carrier/global fallback | Model probability output, not raw X; fit on earlier months only |
| `lr__<tier>`, `hgb__<tier>` | Positive-class `predict_proba` using the tier's cumulative inputs | Model outputs. Quality/availability inherits that tier's assumptions; not input features |

`FlightDate`, `ym` and `sched_hour` are also carried into prediction outputs for
grouping/audit. Undefined ROC-AUC/average precision on empty/single-class reporting
subsets remain undefined; Brier is reported when rows exist. No missing target
is repaired to make metrics computable.

## Handoff examples and boundaries

```python
from toolchainproj.study.evaluate import feature_sets, load

# Requires the separately built and validated study artifact.
df = load()
columns = feature_sets()["t4_weather_without_inbound"]
X = df[columns]                  # 26 named columns, may contain missing features
y = df["y"]                     # binary labels, never an input column
```

Use the existing `run_fold`/evaluation CLI for fitting: `load()` converts types,
but does not fit preprocessing. Train months satisfy `ym < test_month`; test rows
satisfy equality. Review the manifest and coverage before interpreting results.

Congestion additions discussed in the meeting—scheduled arrival/departure demand
in a future window and an aircraft taxi-out/airborne queue—are **not implemented
variables**. `pit_n_waiting` is the current limited gate-backlog proxy. Scheduled
future demand can be considered under S if schedules were known at C; future
actual movements cannot. For T=10:13, C=08:13. Any new feature needs its own
source, timestamp, missing-data and availability entry before joining X.

The full 2023–2025 run now validates 127,319 operated targets, all 72 monthly
111-column artifacts and the 66-column study schema. Every target matches a
weather report under the current lag/age assumption; individual measurements can
still be null. The 20-case independent audit passed. See the
[full-period validation report](pipelineValidation.md) for actual missingness,
17 arrival-clock inconsistencies and the two quarantined weather reports. A first
real temporal fold completed; the full 24-fold study remains to run. See the
[README](README.md) for commands and the
[justification](dataPipelineJustification.md) for design decisions. This document
and its code cross-check were prepared with OpenAI Codex assistance; the team
should review the definitions before sharing results.
