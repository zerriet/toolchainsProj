# Data pipeline justification

This document records why the flight-data pipeline behaves as it does. Update it
when a decision changes, and distinguish implemented behavior from planned work.

## Latest full-period verification (11 November 2026)

The full 2023–2025 run now passes data-handoff checks; see
[pipelineValidation.md](pipelineValidation.md) for measured results and evidence.
All 36 BTS hashes match the recorded snapshot. Monthly processing produced 72
files; the study has 258,269 PIT-touching legs and 127,319 operated targets with
20,436 positive labels (16.05%). All 1,818 cancellations remain separate, including
69 with labels. Every shared source field reconciles between monthly and study
data. No operated target label or tail number is missing.

Three years of KPIT weather supplied 30,864 raw / 30,862 usable reports. Strict
validation first exposed two conflicting reports at 2023-10-17 17:55 UTC. The
production path now explicitly exports and quarantines all rows at that timestamp,
preserving raw CSV bytes and selecting an earlier eligible report. This avoids an
arbitrary first-record choice or an unsupported merge. Normalization without an
explicit quarantine report remains strict and raises; the independent checker
also excludes conflicting timestamps. A regression covers that policy. Eight UTC
hours lack a usable report, but all 127,319 target cutoffs still match a report
within the assumed lag10m/age180m rules; independent SQL agrees on every match.

The 17 inconsistent scheduled arrivals (12 on operated target rows) remain in the
data with null arrival timestamps and cannot feed inbound candidates. The full
20-case independent audit passed all 37 fields; 52 tests pass. A real first
fold trained on 2023 and predicted all 3,175 January 2024 targets for baseline,
LR and HGB; manifests and local MLflow artifacts are saved. The remaining 23
folds and final research conclusions remain the modelling team's next work.

Source nulls were not globally filled: airport-history means/fractions are null
on 29,646 targets, wind/fallback gust on 8, and each weather-code flag on 106,172.
The latter reflects missing code fields, not missing report joins; source-specific
blank-code interpretation remains a review item. Fold-aware LR preprocessing and
native HGB missingness make the outputs usable without changing source semantics.
Readiness means offline modelling under documented schedule/event, weather-lag
and retrospective-inbound limits, not verified historical live availability.
Earlier integration/January-only checkpoints below describe the state before
this executed full-period run and are superseded by this checkpoint.

## Project question and target population

The project predicts whether an operated PIT departure is at least 15 minutes
late, using information available two hours before its scheduled departure.
`DepDel15` is a binary departure-delay label: zero and one are both valid values.
A blank label means the departure-delay outcome is missing.

Source: [Team 17 project proposal](resources/finalProjectResources/06-763%20Final%20Project%20Proposal%20%E2%80%94%20Is%20Your%20Flight%20Already%20Late_.md).

## Modelling handoff and variable contract (11 November 2026)

The modelling team requested a directory of source variables, transformations,
missing-value decisions and prediction-time eligibility. The shared
[variable dictionary](variableDictionary.md) now records those definitions for
all 66 columns in the current constructed study table, all 111 columns in the
verified January monthly audit schema, the requested weather inputs and the
evaluator's added label/grouping/output columns. Fields with identical processing
are grouped explicitly in the monthly appendix. It is stored at the repository
root so it can be shared in Git; the local course review remains in ignored
`resources/`.

The handoff distinguishes a column being present, conceptually eligible under
an availability assumption, and actually selected by the evaluator. S/E/I/W/A/N
labels identify schedule assumptions, past-event proxies, retrospective inbound
experiments, weather-lag assumptions, audit metadata and unavailable outcomes.
Those labels do not establish historical publication or tail-assignment times.
The executable allowlist remains `study.evaluate.feature_sets()`: 6 schedule
features, 11 after PIT context, and 26 after weather by default. Inbound adds six
only with its opt-in flag; deliberately leaky comparisons add four separately.
Neither an own-flight outcome nor every non-target Parquet column belongs in X.

The original monthly artifacts and the study artifact deliberately have different
schemas. Monthly HHMM fields remain validated padded strings and binary flags
are Int8; study HHMM fields are Int64 and flags Float64. Monthly UTC columns are
`scheduled_departure_utc` and `prediction_cutoff_utc` (nanoseconds); study uses
`sched_dep_utc` and `cutoff_utc` (currently microseconds). The dictionary documents
these mappings rather than claiming the two files are interchangeable. The study
re-reads nationwide raw CSV to recover arrivals absent from the PIT-origin monthly
partitions. Its actual-clock columns receive strict integer casting, but currently
only scheduled HHMM fields receive the study Pandera clock-range checks; this
validation gap is documented for follow-up, not described as an existing check.

**Missing-data ownership does not imply filling the complete dataset.** The data
team defines and implements source rules and a reproducible preprocessing
contract. Validated Parquet retains unknown feature measurements; only required
keys, eligibility flags and targets must satisfy their non-null constraints.
The modelling pipeline fits LR medians, indicators, scaling and category encoding
on training folds only; HGB handles numeric missingness and learns categorical
levels from training rows. The dictionary includes all-missing LR columns,
unseen test categories, and the loader's actual string conversion of categories
(a pandas 3.1.1 probe preserved null as missing, rather than a literal `"None"`).
No imputation is fitted across 2023–2025 before the temporal split.

The meeting's alternatives do not supersede the implemented target: operated
PIT gate-departure `DepDel15` classification at T−2h. `DepDelay` is actual minus
scheduled gate departure; exactly 15 minutes is positive. Subtracting scheduled
gate departure from wheels-off includes taxi-out, so it would change the outcome.
Regression, nationwide scope, and wheels-off definitions require an explicit
revised study contract. A departure label on a cancelled record does not establish
mid-flight cancellation. These distinctions are included in the dictionary so
modelling does not silently change the research question.

The dictionary records several limits that affect interpretation: PIT-context
SQL groups by source reporting `FlightDate`, while the exploratory cancellation
helper groups by rolled-over local scheduled date; these may differ at 2400.
`pit_n_waiting` is not a measured runway queue. An unmatched inbound is not proof
that an aircraft had no inbound. Weather flags distinguish unknown values from
absence of a marker: `wx_precip_trace` is false when a matched report's precipitation
is missing, while all matched weather columns are null if no eligible report
exists. Ceiling proxy 12000 is not a cap on genuinely higher reported ceilings.

This addition documents current behaviour; it does not add congestion features,
change model/scoping decisions, fill data, or generate performance results.
Documentation coverage is checked against the study schema, January Parquet
schema and source feature lists. Full-period acquisition, real weather coverage,
independent audit and corrected model evaluation retain their existing status.
Update the dictionary whenever a feature, dtype, source rule, imputer or cutoff
policy changes. The team should review the variable definitions alongside the
source code before treating them as the final modelling contract.

## Download and extract without altering the source

`download_flight_month` in `src/flightdelaypredictor/loadData.py` preserves the nationwide
BTS ZIP and extracted CSV in `data/flights/`. Existing local files are reused.
Temporary `.part` files prevent interrupted downloads or extraction from looking
complete. The CSV member name is read from the archive because it can differ from
the ZIP filename. Files are copied in chunks to avoid loading the complete
uncompressed CSV into memory.

Raw data is preserved so we can reproduce cleaning decisions, inspect exclusions,
and later retrieve inbound aircraft legs. `data/` is excluded from Git, following
[L2's code and data versioning guidance](resources/L2/L2_notes.md).
The original loader keeps existence-based cache behavior by default. Its new
keyword-only `expected_sha256` option verifies the ZIP and re-extracts its CSV;
the optional study always enables this against the teammate's recorded snapshot.
That snapshot identifies bytes, not a BTS-published authenticity guarantee.

## Exclude cancellations from the target and retain them separately

`load_flight_month` reads the raw CSV and selects departures with `Origin == PIT`.
It returns two normalized Polars DataFrames, in this order:

1. Non-cancelled PIT departures, with `Cancelled == 0` and a valid `DepDel15`.
2. Cancelled PIT departures, including those with populated departure labels.

The January 2025 audit found 3,071 PIT departures: 3,004 non-cancelled and 67
cancelled. Of the cancelled records, 65 have missing departure labels and two
have populated labels. Removing missing labels alone would incorrectly retain
the latter two. A gate departure can precede a cancellation; a populated
departure label does not establish that a flight operated.

Cancellation status therefore determines eligibility. `load_flight_month`
rejects missing or non-binary labels among non-cancelled PIT departures instead
of silently removing additional rows. It also checks required columns and binary
cancellation flags, and prints source and partition counts. This implements the
fail-loudly and row-accounting principles in [L1](resources/L1/L1_notes.md).
These are the original normalization checks. The optional study now adds
Pandera gates described in the integration decision below.
The loader also checks normalized PIT `FlightDate` values against the requested
year/month, rejecting a cached or incorrectly named source from another period.
It uses the original reporting date, not the UTC schedule date, so `2400`
rollover does not incorrectly move a record to another source month.

## Process the inclusive 2023–2025 flight period

`flight_months` enumerates `range(start_year, end_year + 1)` and months 1–12.
The default period therefore contains exactly 36 `(year, month)` pairs, from
January 2023 to December 2025. `process_flight_period` in `main.py` calls the
existing loader and Parquet writer for each pair, retaining only output paths
between iterations. This keeps memory use tied to a month of selected PIT
records instead of concatenating three years of nationwide data.

Monthly URLs are constructed for the BTS **Reporting Carrier On-Time
Performance** series. The quarterly DB1B Ticket origin/destination survey is a
different source and is not a substitute for departure-delay outcomes. The
`1987_present` portion is the series name; the requested year and unpadded month
appear at the end of each download filename.

Raw ZIPs and CSVs remain cached. Derived monthly files are rebuilt with current
normalization rules and replace their previous versions rather than append.
Progress identifies each month. A failure stops the batch with its year/month;
earlier completed files remain, and a rerun reuses raw downloads while rebuilding
outputs. Do not silently skip failed months or report a partial period as complete.
This remains a single-writer workflow with per-file replacement, not a transaction
or versioned manifest across the 72 expected monthly Parquet files. The optional
study adds verified inputs, monthly counts, and its own completed-output manifest;
these do not turn the original monthly writer into a batch transaction.

Both processing and query CLIs default to 2023–2025 and accept `--start-year`,
`--end-year`, and optional `--month`. A specific month requires equal start/end
years; invalid periods fail before download. For example:

```bash
uv run python -m flightdelaypredictor.main
uv run python -m flightdelaypredictor.main --start-year 2025 --end-year 2025 --month 1
```

The batch code has offline integration coverage for all 36 months, but the full
real-data download has not been run as part of this change. January 2025 remains
the real-data acceptance baseline.

## Normalize values and types before modelling

`normalize_flight_data` in `src/flightdelaypredictor/processData.py` converts each raw
PIT records into a typed Polars DataFrame without modifying its input.
`load_flight_month` uses `pl.scan_csv(..., infer_schema=False)` to read all fields
as strings, filters PIT origins (after trimming whitespace), and collects those
records with the streaming engine. Normalization uses eager column expressions
so validation stays explicit and easy to inspect. Splitting the normalized
frame by cancellation status preserves types even for empty partitions.

A separate lazy `select(pl.len())` computes the nationwide source count without
collecting a nationwide DataFrame. This means two scans for the audit and PIT
selection; CSV filtering still reads the source. It is not a claim that the
entire workflow is lazy or that full-study performance has been benchmarked.

This replaces the standard-library CSV loop and pandas normalization with the
Polars processing proposed for the project. It avoids first loading data into
pandas merely to convert it. Polars is declared in `pyproject.toml` and resolved
in `uv.lock`, following L2's environment-management guidance. Use
`uv sync --locked` to install the environment. Pandas remains for DuckDB's
`fetchdf()` query results; PyArrow remains available for interoperability.

Polars `with_columns` returns a new frame rather than mutating the input.
Callers now receive `pl.DataFrame` objects and should use Polars operations such
as `select`, `filter`, and `schema`. Polars has no pandas-style row index; source
row order and explicit identifier columns are preserved.

| Data | Normalized representation | Reason |
|---|---|---|
| Blank or whitespace-only cells | Polars null (`None` when accessed in Python) | Missing information stays distinct from a real zero |
| Binary flags and labels | Nullable `Int8` | Retain 0 and 1 while permitting missing outcomes on cancelled flights |
| Calendar components, counts, and delay groups | Nullable `Int64` | These fields describe discrete values |
| Delays, elapsed durations, distance, and other listed measurements | Nullable `Float64` | Preserve units, signed delays, and missing measurements |
| Carrier, airport, aircraft, and flight identifiers | Polars `String` | Preserve category identities, leading zeroes, and literal identifiers such as `NA` |
| `FlightDate` | Polars `Datetime("us")`, without time zone | Retain the local reporting date at midnight and the previous Parquet type |
| Raw HHMM fields | Four-character strings, or missing | Clock times are not decimal quantities; preserve leading zeroes and `2400` |
| PIT scheduled departure | `scheduled_departure_utc`, `Datetime("ns", "UTC")` | Provide a common timestamp for future feature joins and preserve the previous Parquet type |
| Prediction cutoff | `prediction_cutoff_utc`, exactly two elapsed hours earlier | Make the information cutoff explicit |

The transformation strips surrounding whitespace. It removes unnamed columns
only after checking they are entirely empty, and raises an error if an unnamed
column contains data. Named columns that happen to be empty, such as conditional
diversion fields, are retained. Numeric conversion raises on malformed values
instead of silently turning them into missing data. Flags must be binary, and
the cancellation flag, flight date, and scheduled departure time must be present.
Non-cancelled departures must retain valid target labels.
Integer fields accept BTS decimal representations such as `1.00`, but reject
fractional/non-finite values before conversion so casting cannot truncate them.
Polars distinguishes floating-point NaN from null and accepts infinity as a
float. All populated measurement values must be finite: NaN and positive or
negative infinity raise an error, while blank cells remain null. This semantic
check supplements the numeric type, following L3; it does not impose arbitrary
upper delay limits or remove valid negative departure delays.

HHMM fields are validated, including the special value `2400`. UTC timestamps
are constructed only for scheduled departures from PIT, where the time zone is
known. Actual departure and arrival fields remain validated HHMM strings because
assigning their full timestamps also requires date-rollover reasoning and, for
arrivals, destination time zones. The normalization function rejects other origin
airports rather than incorrectly assigning them PIT's time zone.

This step does not impute missing measurements, delete rows, clip extreme delays,
encode categories as arbitrary numeric quantities, or standardize numerical
features. Negative departure delays continue to mean early departures. Numerical
scaling for logistic regression must be fitted separately on each rolling fold's
training data and then applied to that fold's held-out month; the optional
evaluator now does this. The gradient-boosted tree model does not require
numerical scaling.

## Preserve same-day cancellation information with an explicit limitation

`add_retrospective_cancellation_feature` in `src/flightdelaypredictor/processData.py`
adds `retrospective_same_day_prior_cancellations`, as nullable `Int64`, to a copy
of the non-cancelled DataFrame. Both input frames are preserved. It consumes the
normalized UTC schedule and cutoff columns rather than reparsing raw timestamps.

For a departure scheduled at T, the count includes cancellation records whose
scheduled departure is on the same PIT local calendar day and strictly before
T minus two hours. All PIT reporting carriers are combined. For example, a 10:00
departure includes cancellations scheduled before 08:00, and excludes those
scheduled exactly at 08:00 or later. An early departure whose cutoff falls on the
previous day receives zero because no same-day scheduled flight precedes that
cutoff. Days with no matching cancellations also receive zero.

PIT schedules are interpreted in `America/New_York`, converted to UTC, and then
the two-hour duration is subtracted. This avoids treating a daylight-saving
clock change as an ordinary two-hour interval. `2400` rolls into the next local
day. Ambiguous or nonexistent local times raise an error for investigation
instead of silently choosing a timestamp.

**This count is a retrospective proxy, not a verified feature available at
prediction time.** The monthly BTS data contains final cancellation status but
does not identify when the cancellation was announced. An earlier scheduled
flight might only have been cancelled after the target flight's cutoff.
Filtering by schedule alone does not eliminate that leakage.

Keep this proxy out of honest model evaluation and production predictions.
It can support exploratory or explicitly labelled leaky comparisons. To build
the honest same-day feature, obtain cancellation announcement or status-history
timestamps and require both the relevant schedule condition and cancellation
availability strictly before T minus two hours. Without those timestamps, omit
this feature from the honest model and report the limitation; do not fill unknown
availability with a claim that no cancellations were known.

## Store normalized partitions as Parquet

`save_normalized_flight_month` in `src/flightdelaypredictor/processData.py` writes the
two normalized DataFrames to `data/flights/processed/`. For January 2025 the
files are:

- `pit_departures_2025_01.parquet`, containing 3,004 non-cancelled departures.
- `pit_cancellations_2025_01.parquet`, containing 67 cancellation records.

`main.py` saves these frames immediately after each month's loading and
normalization. The retrospective cancellation-feature function remains available
for separate exploration; the batch entry point no longer computes or previews
it automatically, and it is not included in the saved departures file.
Cancellation source records remain
available for later feature construction, subject to the availability limitation
described above. The raw nationwide CSV and ZIP are preserved.

Parquet is the columnar storage format introduced in L1 and proposed for this
project. It stores typed columns and nulls, supports selective column reads, and
is queried directly with DuckDB. Polars writes it directly with
`write_parquet(..., compression="snappy")`, without conversion to pandas or a
persistent DuckDB table. Snappy reduces file size without changing values.
Polars has no implicit row index to save; flight identifiers remain ordinary
columns. Physical file bytes and pandas-specific metadata can change between
writers even when all tabular values and logical types agree. Consumers needing
nullable pandas dtypes should request `dtype_backend="pyarrow"` when reading.

Each file is first written to `.parquet.part` and then renamed to its final
name. A successful rerun replaces the corresponding monthly file instead of
appending duplicate records. The replacement is per file, not a transaction
covering both partitions. The output folder is covered by the existing `data/`
Git ignore rule.

Reload a partition with:

```python
import polars as pl

departures_df = pl.read_parquet("data/flights/processed/pit_departures_2025_01.parquet")
cancellations_df = pl.read_parquet("data/flights/processed/pit_cancellations_2025_01.parquet")
```

## Query Parquet directly with DuckDB

`connect_flight_data` in `src/flightdelaypredictor/queryData.py` opens an in-memory
DuckDB connection and creates two SQL views, `departures` and `cancellations`,
over existing monthly Parquet files. It accepts a single `Path` for each
partition or explicit lists of monthly paths. The two lists must be nonempty,
equal in length, and free of repeated paths, preventing accidental double
counting. `connect_flight_period` constructs the exact expected monthly filenames
for the selected period. All requested files must exist; this deliberately
avoids broad globs that could include other years or silently omit missing
months. DuckDB reads across the list without a combined DataFrame or persistent
table. No automatic filling of missing columns across months is requested;
cross-month schema consistency still needs a complete validation contract.
DuckDB is declared in `pyproject.toml`
and resolved in `uv.lock`. This implements the proposal's embedded analytical
engine and L1's example of SQL over Parquet without running a database server.

The views refer to the Parquet files; the code does not first load the complete
files into pandas or copy them into persistent database tables. DuckDB can select
the required columns and apply query filters while reading the files. File paths
are passed through DuckDB's relation API rather than interpolated into SQL, so
paths containing quotes work. Missing files produce an explicit error. The SQL
session time zone is set to UTC to keep timestamp display consistent with the
normalized UTC columns. A context manager closes the connection after use.
`pytz` is also declared and locked because this DuckDB version requires it when
converting timezone-aware SQL timestamps to Python values. Schedule construction
now uses Polars time-zone expressions; the exploratory cancellation counter
uses the standard library's `zoneinfo` for local calendar-day grouping.

`run_example_queries` returns a dictionary of pandas DataFrames containing:

1. Partition counts, cancelled-row counts, and missing `DepDel15` counts. January
   2025 must show 3,004 departures with zero cancelled rows and zero missing labels,
   and 67 cancellations with 65 missing labels.
2. Daily departure counts, delayed-departure counts, delay percentages, and final
   cancellation totals. These are retrospective descriptive summaries; full-day
   cancellation totals are not features available at T minus two hours.
3. Cancelled flights whose labels are populated, using `DepDel15 IS NOT NULL`.
   This includes zero as a valid label and retrieves the two known January cases.

The daily query aggregates each partition by date before joining. Joining raw
departures to raw cancellations on date would create one row per matching pair
and inflate both counts. A full outer join retains dates represented in only one
partition. Missing counts become zero, while a delay percentage with no operated
departures remains null because its denominator is unavailable. SQL percentages
are descriptive calculations, not feature scaling or model evaluation.

Run only the queries against the existing January files from the project root:

```bash
uv run python -m flightdelaypredictor.queryData --start-year 2025 --end-year 2025 --month 1
```

The command prints up to ten rows of each result. The full pipeline command,
`uv run python -m flightdelaypredictor.main`, also runs these queries after saving the
normalized Parquet files. To write a different query, use the same connection:

```python
from pathlib import Path
from flightdelaypredictor.queryData import connect_flight_data

folder = Path("data/flights/processed")
with connect_flight_data(
    folder / "pit_departures_2025_01.parquet",
    folder / "pit_cancellations_2025_01.parquet",
) as connection:
    delay_summary_df = connection.execute("""
        SELECT
            Reporting_Airline,
            COUNT(*) AS departures,
            ROUND(100.0 * AVG(DepDel15), 2) AS delay_percent
        FROM departures
        GROUP BY Reporting_Airline
        ORDER BY departures DESC, Reporting_Airline
    """).fetchdf()
    schema_df = connection.execute("DESCRIBE departures").fetchdf()
```

The example queries read source files without modifying them. SQL result types
follow DuckDB's expressions and pandas conversion, so callers should inspect a
result's schema when using it as a new processing input. Normalized source types
continue to be defined by the saved Parquet schema.

## Keep inspection and processing understandable

The two earlier inspection functions remain available for investigating missing
labels and cancellations with populated labels in the raw CSV. They do not
define the target population. `main.py` runs monthly loading and writing, reports
progress and partition counts, then queries the selected monthly outputs together.
The normalized target and cancellation frames are persisted as Parquet. Call the
exploratory feature function separately if needed; it returns an in-memory frame.
The nationwide CSV is scanned directly with Polars, and only PIT records are
collected for normalization. The earlier raw-data inspection helpers still use
the standard library's CSV reader. The optional study now provides Pandera
validation and separate inbound-leg extraction. Full real-period verification
remains outstanding.

## Review against L3–L5 course materials (11 November 2026)

The review compared the lecture notes, study summaries, slides, and demo source
with the current loader, normalizer, Parquet writer, DuckDB queries, and tests.
The demos were inspected without running them or modifying course resources.
They illustrate patterns rather than an extra final-project rubric.

| Course principle | Assessment for this pipeline |
|---|---|
| [L3: schema, keys, types, and constraints](resources/L3/L3_notes.md) | Required fields, binary labels, null handling, and UTC schedules are checked. The review found that infinity passed float conversion; populated measurements now must be finite. A complete schema, units dictionary, and candidate-key audit remain outstanding. |
| [L3: relational normalization](resources/L3/L3_notes.md) | This is distinct from our value/type normalization and from model feature scaling. One row per flight with typed measurement columns is appropriate for this analytical stage. Airport/carrier lookup tables can be added when authoritative metadata is needed; do not unpivot every BTS field solely to imitate the sensor example. |
| [L3: SQL nulls and joins](resources/L3/L3_notes.md) | Existing queries use `IS NULL`/`IS NOT NULL`, distinguish zero from missing labels, and aggregate partitions before joining. Full outer joins retain cancellation-only dates, and undefined percentages stay null. Keep these behaviors. |
| [L4: OLAP and direct Parquet queries](resources/L4/L4_notes.md) | Historical flight analysis fits Parquet plus embedded DuckDB. PostgreSQL, ORM layers, and B-tree indexes are not needed for this batch workload. Parquet views do not acquire database-enforced primary or foreign keys. |
| [L4: partitioning and row groups](resources/L4/L4_notes.md) | Two monthly files are a reasonable starting layout. January has one row group per file and only 3,004/67 rows; daily, airport, or carrier subdivisions would create tiny files. Multi-month querying was subsequently implemented with explicit file lists. |
| [L5: vectorized and lazy execution](resources/L5/L5_notes.md) | Normalization operates on whole columns; loops over column names are not Python row-by-row cleaning. CSV selection is lazy, then PIT validation is eager. The two scans serve source-count auditing and PIT collection. A single fully lazy pipeline is not required merely because the demo uses one. |
| [L5: restartable stages and cache identity](resources/L5/L5_notes.md) | Download, normalization, writing, and querying have separate functions. `.part` replacement and overwrite-on-rerun protect individual outputs. There is no transaction across both files, nor an input/configuration manifest. Derived files are rebuilt rather than reused based on existence, so do not claim a stale derived-cache bug already exists. |

The candidate flight key checked in January was `(FlightDate, Reporting_Airline,
Flight_Number_Reporting_Airline, Origin, Dest, CRSDepTime)`: zero duplicate groups
and no null key fields across all 3,071 PIT records. This is evidence for one
month, not a proven study-wide primary key. Audit all months, investigate
collisions, and document a policy before enforcing uniqueness or deduplicating.
`Tail_Number` should not be required as a flight key because cancellations can
lack it.

Priorities before scaling or handing features to the modelling team:

1. Define a complete validation contract and units, including calendar/date
   consistency. Source-month checks are now implemented for PIT reporting dates.
   Persist row counts, null rates, and
   candidate-key collisions as monthly audits. Study Pandera gates and per-month
   counts are now implemented; systematic null-rate/coverage reports still need
   full-data review.
2. Record raw checksums, normalization/code version, parameters, and output
   schemas/hashes in stage metadata. If processed-output caching is introduced,
   validate those inputs/settings before reuse. Publish a completed batch
   manifest last if consumers need a consistent departures/cancellations pair.
3. Explicit multi-month file selection is now implemented. Inspect `EXPLAIN` or
   `EXPLAIN ANALYZE` on representative filtered queries. Month names in the
   existing filenames are not Hive directory partitions and do not alone prove
   automatic file pruning. Benchmark before changing layout or row-group sizes.
4. Build feature tables with an explicit allowlist at T−2h. The normalized audit
   files retain outcomes such as `DepDelay`, `DepTime`, and arrival information;
   passing every non-target column into a model would leak future information.
   Keep those fields for auditing, not as automatically eligible predictors.

Do not copy the sensor demo's rule to drop constant or mostly missing columns
into this source-normalization stage: `Origin` is deliberately constant for PIT,
and diversion/cancellation fields are conditionally empty. Do not median-fill
labels or fit imputation on the full study. Any model imputation belongs inside
the training folds with its affected-row count reported. Likewise, `lag()` over
final aircraft outcomes does not establish that the values were known at T−2h.

The exploratory cancellation counter still uses Python iteration and binary
search after normalization. It is not a nested all-pairs scan, is small for PIT,
and remains outside honest model evaluation. Profile it before replacing it with
a sorted cumulative/as-of operation; preserve strict cutoff, local-day, empty
partition, and DST behavior if changed. No speedup is claimed from the course's
benchmark figures.

## Verification

January 2025 acceptance checks are 539,747 nationwide records, 3,071 PIT
departures, 3,004 non-cancelled target records, and 67 retained cancellations.
All target records must have `Cancelled == 0` and binary `DepDel15` values.
The two cancelled records with labels must occur only in the cancellation list.
Feature checks cover the strict cutoff boundary, exclusion of the previous and
following days, no matching cancellations, and unsorted source rows. Time checks
cover midnight rollover and daylight-saving transitions.
Normalization checks cover missing values versus zero, nullable dtypes,
identifier preservation, signed delays, empty partitions, original-frame
preservation, unnamed-column handling, malformed numeric data, and UTC cutoffs.
Parquet round-trip checks compare loaded frames to their normalized inputs,
including nullable dtypes, missing values, leading-zero identifiers, and UTC
timestamps. Empty cancellation partitions must also remain readable with their
schema intact. Rerunning the writer must replace existing output successfully.
DuckDB checks cover partition counts and null handling, valid zero labels,
daily aggregates without join multiplication, dates present in only one
partition, empty cancellation files, identifier and UTC timestamp semantics,
paths containing quotes, and missing-file errors. Querying must leave the Parquet
source bytes unchanged.

On 11 November 2026, the migration passed all 24 automated tests and the full
January pipeline. The Polars frames and newly written Parquet files were
compared with a separately saved pandas baseline for both January partitions:
all values, nulls, column types, column order, and row order matched across
3,004 × 111 departures and 67 × 111 cancellations, including the 439 delayed
operated departures. Additional checks cover direct CSV identifier preservation,
whitespace in origins, no PIT records, fractional integer rejection, and DST
failures through the actual Polars normalizer. This verifies January behavior,
not full-period coverage or a performance benchmark.

After the L3–L5 review, all 25 tests passed, including rejection of infinite
ordinary and diversion measurements. Re-loading January with the stricter check
still matched every value, type, and row order in both existing normalized
Parquet files; the delayed-departure count remained 439. No raw or processed
flight data was rewritten during this review.

The subsequent 2023–2025 batch change passed all 31 tests. A 36-month offline
integration test replaces only the HTTP transfer with tiny ZIP fixtures and
exercises the real extraction, normalization, writing, combined SQL, raw-cache
reuse, reruns, and missing-month detection. Tests also cover invalid periods,
duplicate file lists, reporting-date mismatches, and stopping at a failed month.
The processing and standalone-query CLIs were run successfully on real January
2025, reproducing 3,004 departures and 67 cancellations. The full real-data
three-year acquisition and study-wide schema validation remain outstanding.

## Integrating the modelling branch (11 November 2026)

**Source and scope.** Useful code was selectively adapted from
`origin/feature/full-pipeline-models` at `c5a8872`, into
`src/study/`. No wholesale branch merge was made. Existing monthly
APIs, outputs and the original 31 tests remain intact. Added dependencies are
`airportsdata`, `pandera`, `scikit-learn`, `matplotlib`, and `mlflow`, recorded in
`pyproject.toml`/`uv.lock`. The extension uses relative package imports and module
CLIs; the original standalone `pit_model` scripts are not installed alongside it.

The retained ideas are streamed downloads with checksums, PIT-touching leg
extraction, DuckDB feature joins, Pandera gates, the baseline/LR/HGB comparison,
expanding monthly folds, paired whole-day bootstrap, calibration plots, and an
independent standard-library raw-data recomputation. Reported branch scores
were not imported: corrected feature definitions require new evaluation.

### Input identity and output separation

The study enumerates the exact selected months and uses the existing
`data/flights/` nationwide cache. `source_SHA256SUMS` preserves the teammate's
historical 36-flight/3-weather snapshot; only its flight entries verify these
BTS requests. A mismatch stops processing. Verified mode re-extracts the checked
ZIP even if its CSV already exists, so an edited CSV cannot bypass verification.
The original loader's default reuse policy is preserved for compatibility.

Weather now requests `skyc1..4` and `skyl1..4`, so the old skyc1-only weather hashes
cannot verify it. Files are named `kpit_YEAR_layers4_v1.csv`, with a sidecar
recording the exact request URL, locally recorded SHA256, acquisition time, and
code identity. Subsequent reads verify that identity and checksum. This detects
cache changes after acquisition; it is not an independent upstream checksum.
Malformed/empty responses are rejected before publishing the cache.

Study legs and targets go to `data/study/interim/` and `data/study/clean/`;
counts/evaluation/audit artifacts go to `results/study/`. Monthly departures and
cancellations in `data/flights/processed/` remain intact. A selected study table
replaces the preceding study table rather than appending. Per-file writes use
`.part` replacement and the manifest is written last. This is still a
single-writer workflow, not an atomic transaction spanning all artifacts.

The manifest records input/output hashes, selected months, code commit/dirty
state, source-file and dependency-lock hashes, and timing assumptions. Evaluation
checks the published study output hashes and expected test-month coverage before
fitting, and records the model configuration, seed, exact training/test months,
counts, predictions, metrics and plots in its own manifest and local MLflow runs.
MLflow artifacts are explicitly kept under the selected output directory.

### Corrected time and availability definitions

| Review finding | Integrated decision | Reason |
|---|---|---|
| Adding 24 UTC hours after local arrival conversion shifts overnight DST flights by an hour | Scheduled arrival = UTC scheduled departure + BTS `CRSElapsedTime`; audit destination local HHMM | Duration arithmetic respects spring/fall offset changes without guessing the arrival date |
| Branch dropped DST/problem-block rows and duplicates silently | Refuse ambiguous/nonexistent departure clocks and key collisions; retain arrival-clock inconsistencies with null scheduled arrival and an audit flag | Investigate source problems without silently changing target eligibility; inconsistent arrivals cannot feed inbound candidates |
| Final cancellation erased a previously recorded gate event | Count gate events strictly before cutoff regardless of eventual cancellation; waiting = scheduled-before minus observed gate departures | A flight can leave the gate, return, then cancel; final outcome must not alter an earlier event |
| Inbound `airborne` label was based on gate departure | Rename to `gate_departed`; use past gate/arrival events without final-cancellation gating | BTS departure time does not establish takeoff |
| Missing inbound departure was treated as a measured delay | `not_observed_departed`, null `in_known_delay`, separate elapsed-since-schedule feature | Absence in a retrospective archive is not a confirmed live status or an announced cancellation |
| “First flight” was really no matched same-day PIT arrival | Rename `no_same_day_pit_inbound` and move into the inbound feature tier | PIT-touching legs do not show every flight the aircraft flew |
| Final tail numbers lack assignment history | Inbound tier is omitted from default evaluation; opt in with `--include-retrospective-inbound` | Matching the aircraft that eventually flew does not prove that assignment was known at T−2h |
| Observation timestamp treated as publication time | Default assumed availability = observation + 10 minutes; strict availability < cutoff, observation age ≤180 minutes | Explicit, configurable approximation; publication latency still needs evidence/sensitivity analysis |

The 10-minute lag is a study assumption, not a source-derived guarantee. Even
with strict event cutoffs, retrospective schedules and operational event records
may differ from the live feed available then. The default experiment should be
described with those limits. No pre-period buffer is automatically acquired;
first-day inbound/weather history may be incomplete, and that boundary is
recorded in the manifest.

### Corrected weather semantics

The ceiling is the lowest reported BKN/OVC/VV height **across all four layers**.
A first FEW layer at 800 feet followed by BKN at 1,500 feet therefore yields
1,500, rather than the branch's 12,000-foot clear-sky proxy. Reported sky with no
ceiling layer uses the explicit 12,000-foot proxy; all sky missing, or a ceiling
layer with missing height, remains null and carries `wx_ceiling_unknown`.

Source wind is knots, visibility statute miles, temperature/dewpoint Fahrenheit,
ceiling feet above ground level, and precipitation inches. Null gust falls back
to reported sustained wind; raw gust remains available for audit. Trace
precipitation gets a boolean flag and the explicit numeric encoding 0.001 inches,
which is not a claimed precise measurement. Missing weather codes remain null.
Nonfinite/malformed numerics fail. Identical selected reports may repeat;
conflicting reports at one timestamp fail by default. The full-run production
path now exports and quarantines all conflicting rows, as documented above,
rather than keeping an arbitrary first report. Real-data coverage and these assumptions still need review.

### Validation, evaluation and audit gates

Flight identifiers remain strings. Pandera checks flight keys, HHMM, cancellation
and diversion flags, positive schedule duration, target population, label/delay
consistency, cutoff arithmetic, event eligibility and weather age. Operated
missing labels are errors, not silently dropped rows. Final cancellation and
full-day outcomes appear only in explicitly leaky allowlists, never default
features. The original retrospective cancellation helper remains exploratory.

The baseline uses training-hour × carrier rates with carrier/global fallback.
LR learns imputation, indicators, scaling and categorical encoding within each
fold. HGB learns category levels from training rows; previously unseen test
categories become missing. Expanding folds train strictly before each test month;
empty or single-class training fails. Empty/single-class reporting subsets retain
undefined AUC/AP as null while Brier remains defined when rows exist.

ROC-AUC, average precision (labelled `pr_auc` in the inherited output), Brier,
morning/afternoon subsets, fold variation, paired whole-day bootstrap intervals
and calibration plots are retained. Bootstrap AUC excludes single-class draws;
undefined intervals remain null. The reliability plot uses the predeclared last
non-leaky HGB tier, rather than choosing a winner using test AUC. Fold workers
default to one, with bounded native thread pools. Full fitted models are not
serialized for deployment by this stage; reproducing a fold uses its recorded
configuration and data/code identities.

The independent checker reads raw ZIPs with `csv`, converts clocks with
`zoneinfo`, and recomputes 37 fields using plain Python without importing feature
construction. It requires all 20 selected cases and exits nonzero on any mismatch.
Hardcoded assertions about model behaviour from the branch's generated narrative
were removed. A passing numerical recomputation still cannot establish historical
publication or aircraft-assignment availability.

### Evidence and remaining work

All **51 tests** pass: the original 31 plus 20 new regression/integration checks.
New checks cover both overnight DST transitions, arrival-clock inconsistencies,
final-cancellation invariance, null/exact-cutoff gate events, inbound status,
all-layer/missing/conflicting weather, strict availability/freshness, verified ZIP
re-extraction, weather cache identity, schema failures, independent-audit mismatch
and coverage failure, and a synthetic study CLI round trip. A real estimator
smoke test runs baseline/LR/HGB and writes/verifies local MLflow artifacts; another
checks that changing future outcomes does not change an earlier fold.

Real January 2025 verification reads the checked source ZIP: 539,747 nationwide
rows, 6,138 PIT-touching legs, zero arrival-clock mismatches, 3,004 operated PIT
targets, and 439 delayed labels. It deliberately used an empty weather frame and
did not replace existing monthly Parquet files. These are flight-stage checks,
not real weather coverage or model-quality evidence. No full 36-month acquisition,
real 20-case audit, or corrected full-data model evaluation was completed here.
The next team task is to inspect real weather, run the full audit, review the
first temporal fold, and regenerate all reported results with the corrected code.

## AI assistance disclosure

OpenAI Codex assisted with the download and extraction functions, inspection
functions, cancellation partitioning, retrospective feature calculation,
pandas normalization and its subsequent Polars migration, Parquet persistence,
DuckDB queries, monthly batch orchestration, validation checks, and
this decision record. The optional study adapts the teammate's branch at
`c5a8872`, whose README credits Claude Code. Codex assisted with integration,
review fixes, additional tests and provenance, the modelling variable dictionary,
and documentation updates; this
preserves the teammate's contribution rather than claiming sole authorship.
The team should review these
decisions and be able to explain the implementation before submission, as
required by the [course syllabus](resources/courseSyllabus.md).
