# Data pipeline justification

This document records why the flight-data pipeline behaves as it does. Update it
when a decision changes, and distinguish implemented behavior from planned work.

## Project question and target population

The project predicts whether an operated PIT departure is at least 15 minutes
late, using information available two hours before its scheduled departure.
`DepDel15` is a binary departure-delay label: zero and one are both valid values.
A blank label means the departure-delay outcome is missing.

Source: [Team 17 project proposal](resources/finalProjectResources/06-763%20Final%20Project%20Proposal%20%E2%80%94%20Is%20Your%20Flight%20Already%20Late_.md).

## Download and extract without altering the source

`download_flight_month` in `src/toolchainproj/loadData.py` preserves the nationwide
BTS ZIP and extracted CSV in `data/flights/`. Existing local files are reused.
Temporary `.part` files prevent interrupted downloads or extraction from looking
complete. The CSV member name is read from the archive because it can differ from
the ZIP filename. Files are copied in chunks to avoid loading the complete
uncompressed CSV into memory.

Raw data is preserved so we can reproduce cleaning decisions, inspect exclusions,
and later retrieve inbound aircraft legs. `data/` is excluded from Git, following
[L2's code and data versioning guidance](resources/L2/L2_notes.md).
File existence is only a cache check; SHA256 verification is still planned.

## Exclude cancellations from the target and retain them separately

`load_flight_month` reads the raw CSV and selects departures with `Origin == PIT`.
It returns two normalized pandas DataFrames, in this order:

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
These are initial checks, not the full planned Pandera validation layer.

## Normalize values and types before modelling

`normalize_flight_data` in `src/toolchainproj/processData.py` converts each raw
PIT partition into a typed DataFrame. It takes a DataFrame and returns a copy.
`load_flight_month` builds the raw frames from the selected records and calls
this function before returning them. This preserves the source and makes types
consistent between the target and cancellation frames, including empty frames.

Pandas is declared in `pyproject.toml` and resolved in `uv.lock`, following L2's
environment-management guidance. Use `uv sync` to install the locked environment.

| Data | Normalized representation | Reason |
|---|---|---|
| Blank or whitespace-only cells | `pd.NA` | Missing information stays distinct from a real zero |
| Binary flags and labels | Nullable `Int8` | Retain 0 and 1 while permitting missing outcomes on cancelled flights |
| Calendar components, counts, and delay groups | Nullable `Int64` | These fields describe discrete values |
| Delays, elapsed durations, distance, and other listed measurements | Nullable `Float64` | Preserve units, signed delays, and missing measurements |
| Carrier, airport, aircraft, and flight identifiers | Pandas `string` | Preserve category identities, leading zeroes, and literal identifiers such as `NA` |
| `FlightDate` | Pandas datetime | Support date filtering and the future rolling monthly split; retain the local reporting date |
| Raw HHMM fields | Four-character strings, or missing | Clock times are not decimal quantities; preserve leading zeroes and `2400` |
| PIT scheduled departure | `scheduled_departure_utc`, a timezone-aware UTC datetime | Provide a common timestamp for future feature joins |
| Prediction cutoff | `prediction_cutoff_utc`, exactly two elapsed hours earlier | Make the information cutoff explicit |

The transformation strips surrounding whitespace. It removes unnamed columns
only after checking they are entirely empty, and raises an error if an unnamed
column contains data. Named columns that happen to be empty, such as conditional
diversion fields, are retained. Numeric conversion raises on malformed values
instead of silently turning them into missing data. Flags must be binary, and
the cancellation flag, flight date, and scheduled departure time must be present.
Non-cancelled departures must retain valid target labels.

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
training data and then applied to that fold's held-out month. The planned
gradient-boosted tree model generally does not require numerical scaling.

## Preserve same-day cancellation information with an explicit limitation

`add_retrospective_cancellation_feature` in `src/toolchainproj/processData.py`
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

`save_normalized_flight_month` in `src/toolchainproj/processData.py` writes the
two normalized DataFrames to `data/flights/processed/`. For January 2025 the
files are:

- `pit_departures_2025_01.parquet`, containing 3,004 non-cancelled departures.
- `pit_cancellations_2025_01.parquet`, containing 67 cancellation records.

`main.py` saves these frames immediately after loading and normalization. The
retrospective cancellation feature is calculated afterwards for exploration and
is not included in the saved departures file. Cancellation source records remain
available for later feature construction, subject to the availability limitation
described above. The raw nationwide CSV and ZIP are preserved.

Parquet is the columnar storage format introduced in L1 and proposed for this
project. It stores typed columns and nulls, supports selective column reads, and
is queried directly with DuckDB. Pandas writes it through PyArrow, which is now
declared in `pyproject.toml` and pinned by `uv.lock`. Snappy compression reduces
file size without changing values. `index=False` omits the incidental pandas row
index; flight identifiers remain ordinary columns.

Each file is first written to `.parquet.part` and then renamed to its final
name. A successful rerun replaces the corresponding monthly file instead of
appending duplicate records. The replacement is per file, not a transaction
covering both partitions. The output folder is covered by the existing `data/`
Git ignore rule.

Reload a partition with:

```python
import pandas as pd

departures_df = pd.read_parquet("data/flights/processed/pit_departures_2025_01.parquet")
cancellations_df = pd.read_parquet("data/flights/processed/pit_cancellations_2025_01.parquet")
```

## Query Parquet directly with DuckDB

`connect_flight_data` in `src/toolchainproj/queryData.py` opens an in-memory
DuckDB connection and creates two SQL views, `departures` and `cancellations`,
over the existing monthly Parquet files. DuckDB is declared in `pyproject.toml`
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
continues to use the standard library's `zoneinfo`.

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
uv run python -m toolchainproj.queryData
```

The command prints up to ten rows of each result. The full pipeline command,
`uv run python -m toolchainproj.main`, also runs these queries after saving the
normalized Parquet files. To write a different query, use the same connection:

```python
from pathlib import Path
from toolchainproj.queryData import connect_flight_data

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
define the target population. `main.py` now calls the loader and feature function
and reports counts, saved Parquet paths, DuckDB query summaries, a small DataFrame
preview, and selected column types. The normalized target and cancellation frames are persisted as
Parquet; the exploratory frame with the retrospective feature remains in memory.
The nationwide CSV is scanned with the standard library, keeping only PIT rows
in memory before building the pandas frames. Polars and Pandera
remain planned components from the proposal.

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

## AI assistance disclosure

OpenAI Codex assisted with the download and extraction functions, inspection
functions, cancellation partitioning, retrospective feature calculation,
pandas normalization, Parquet persistence, DuckDB queries, validation checks, and
this decision record.
The team should review these
decisions and be able to explain the implementation before submission, as
required by the [course syllabus](resources/courseSyllabus.md).
