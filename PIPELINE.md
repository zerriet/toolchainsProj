# Data pipeline guide

## 0. Setup environment

- From the repository root, install the project's Python version and sync the dependencies from `uv.lock`.
  ```bash
  uv sync
  ```
- To open the raw-data notebook after downloading the data, run:
  ```bash
   uv run --locked jupyter lab notebooks/explore_raw.ipynb
  ```

## 1. Download raw data

From the repository root, run:

```bash
uv run python scripts/download.py
```

By default, this downloads monthly BTS flight data and routine and special weather reports for all
362 IEM stations in [the station dictionary](src/utils/station_codes.py) for
2023–2025. Each nationwide BTS month goes to `data/raw/bts/` as a Parquet file.
The downloader removes the temporary BTS ZIP after conversion.
It also saves the OurAirports runway inventory to `data/raw/runways.csv`.

Use `--start YYYY-MM` and `--end YYYY-MM` to select an inclusive range for both  
sources. Each IEM request covers one station for the full selected range.

```bash
# Download January 2025 BTS and weather for all stations
uv run python scripts/download.py --start 2025-01 --end 2025-01

# Download only BTS for 2024
uv run python scripts/download.py --source bts --start 2024-01 --end 2024-12

# Download full-year 2025 weather for PIT
uv run python scripts/download.py --source weather --start 2025-01 --end 2025-12 --location PIT

# Download only the runway inventory
uv run python scripts/download.py --source runways
```

## 2. Prepare monthly features

```bash
uv run python scripts/02_prepare_data.py
```

BTS preprocessing excludes cancelled and diverted flights and flights with
`PBI` or `DJT` at either endpoint. 

BTS and ASOS preprocessing writes `data/filtered/bts/bts-YYYY-MM.parquet` and
`data/filtered/asos/asos-YYYY-MM.parquet` with one day of context on each side
of the UTC month. Runway data is shared across months. Each
`data/processed/features-YYYY-MM.parquet` contains only the core month's flights.
Prior-leg and weather matches can only use history present in the chunk.
Each run rebuilds the discovered partitions from raw inputs.
Open `notebooks/explore_processed.ipynb` to analyze the monthly outputs together.


## 3. Split data for departure-delay models

```bash
uv run python scripts/03_split_data.py
```

The script writes `data/split/train.parquet`, `data/split/val.parquet`, and
`data/split/test.parquet`. It sorts flights by scheduled UTC departure and
allocates approximately 80%, 10%, and 10% of labeled rows in that order. Tied
departure times stay together, so the proportions can vary slightly. Use
`--ratios TRAIN VAL TEST` to change the fractions. Rows with a missing
scheduled UTC departure or departure-delay label are excluded.

```python
from src.dataset import FlightDelayDataset

X, y, metadata = FlightDelayDataset("val").collect()
# Project model inputs lazily when you only need selected columns.
routes = FlightDelayDataset("train").X.select("Origin", "Dest")
```

`X` includes the recorded schedule, departure weather matched at or before
the two-hour cutoff, and derived aircraft, traffic, and runway features.
`y` is signed departure delay in minutes, so early departures have negative
labels. `metadata` retains the aircraft registration and actual flight
outcomes. Each Parquet holds all three groups in the same row order.
The [column reference](docs/dataset-columns.md) describes the historical
sources used to build the features.

Use the loader to stream feature and label batches from a split. Set the seed
and epoch to reproduce a shuffled order. Shuffling mixes Parquet row groups
and rows within a bounded window of batches. Increase `shuffle_batches` to
mix more rows per window. The default unshuffled order is chronological.

```python
from src.dataset import FlightDelayDataLoader, FlightDelayDataset

loader = FlightDelayDataLoader(
    FlightDelayDataset("train"),
    batch_size=4096,
    shuffle=True,
    seed=42,
    drop_last=True,
    columns=["Distance", "tmpf", "sknt"],
)
loader.set_epoch(0)
X_batch, y_batch = next(iter(loader))
```
