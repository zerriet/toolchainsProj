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

Use `--start YYYY-MM` and `--end YYYY-MM` to select an inclusive range for both  
sources. Each IEM request covers one station for the full selected range.

```bash
# Download January 2025 BTS and weather for all stations
uv run python scripts/download.py --start 2025-01 --end 2025-01

# Download only BTS for 2024
uv run python scripts/download.py --source bts --start 2024-01 --end 2024-12

# Download full-year 2025 weather for PIT
uv run python scripts/download.py --source weather --start 2025-01 --end 2025-12 --location PIT
```
