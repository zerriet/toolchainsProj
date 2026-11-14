# Data pipeline guide

The pipeline builds one time-sorted table of operated PIT departures, with
features computed as they were knowable two hours before scheduled departure.
It does not split the data: the modelling side builds rolling monthly folds
from the table. See [revisionHistory.md](revisionHistory.md) for why it
works this way.

## 0. Setup environment

From the repository root, install the project's Python version and sync the
dependencies from `uv.lock`, including the test tools:

```bash
uv sync
uv run pytest        # tests of the timing rules, on small hand-built frames
```

## 1. Download raw data

```bash
uv run python scripts/01_download.py
```

By default this downloads, for 2023-01 to 2026-08:

- nationwide monthly BTS flight data, saved as Parquet in `data/raw/bts/`
  (the temporary ZIP is removed after conversion);
- routine and special ASOS weather reports for the target airport (PIT) in
  `data/raw/asos/PIT/`;
- the OurAirports runway inventory, `data/raw/runways.csv`.

Use `--start YYYY-MM` and `--end YYYY-MM` for an inclusive range, `--source`
to download one source, and `--location all` for weather from every station in
[the station dictionary](src/utils/station_codes.py).

```bash
# January 2025 only
uv run python scripts/01_download.py --start 2025-01 --end 2025-01

# Only the runway inventory
uv run python scripts/01_download.py --source runways
```

Weather files saved before the four-sky-layer change are refetched
automatically.

## 2. Build the feature table

```bash
uv run python scripts/02_prepare_data.py --start 2023-01 --end 2026-08
```

The script validates the raw files, then:

1. keeps every flight departing from or arriving at PIT, **including cancelled
   and diverted flights**, because features count them (scheduled traffic,
   flights still waiting, inbound aircraft);
2. normalizes ASOS reports: no forward-filling, conflicting reports at the same
   minute quarantined to `data/quarantine/`, rule-based fills kept in separate
   `_filled` columns;
3. builds the four feature tiers at the cutoff (scheduled departure − 2 h). An
   observed event counts only if it happened at least 10 minutes before the
   cutoff, and weather must be at most 3 hours old. Both are assumptions,
   recorded in the manifest;
4. keeps operated departures (diverted included) as targets and writes:

| Output | Contents |
|---|---|
| `data/processed/pit_departures.parquet` | One row per operated PIT departure, sorted by scheduled UTC departure |
| `data/processed/row_counts.csv` | Rows after every step |
| `data/processed/manifest.json` | Git commit, input hashes, settings and row counts; log it with each MLflow run |
| `data/filtered/bts_legs.parquet`, `asos_reports.parquet` | Intermediate legs and reports, for inspection |

The table contains no scaling, imputation or encoding: fit those per fold.
Columns are described in [docs/dataset-columns.md](docs/dataset-columns.md).

## 3. Load data for modelling

```python
from datetime import date
from src.dataset import FlightDelayDataset

# One rolling-origin fold: train on everything before February 2024, test on February.
train = FlightDelayDataset(end=date(2024, 2, 1), tier=4)
test = FlightDelayDataset(start=date(2024, 2, 1), end=date(2024, 3, 1), tier=4)
X_train, y_train, meta_train = train.collect()
```

`y` is signed departure delay in minutes. Derive the ≥ 15-minute label or delay
classes on the modelling side. When building a fold, drop training rows whose
`label_known_utc` is on or after the fold's test start, because those labels
were not yet known. See [docs/dataset-and-dataloader.md](docs/dataset-and-dataloader.md)
for tiers, the leaky comparison set and the batch loader.
