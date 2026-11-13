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


## 3. 