"""Read and validate the raw flight, weather, and runway datasets."""

import re
import sys
from collections.abc import Collection, Iterator
from datetime import date
from itertools import chain
from pathlib import Path

import pandera.polars as pa
import polars as pl
from pandera.errors import SchemaErrors

from src.utils.constants import (
    ASOS_COLUMNS, ASOS_DATA_PATH, BTS_COLUMNS, RAW_DATA_PATH, RUNWAY_COLUMNS, RUNWAYS_PATH,
)

from .schema import ASOS_SCHEMA, BTS_SCHEMA, RUNWAY_SCHEMA


def _parquet_files(directory: Path, pattern: str) -> list[Path]:
    paths = sorted(directory.glob(pattern))
    if not paths:
        raise FileNotFoundError(f"No Parquet files matching {pattern!r} in {directory}")
    return paths


def _warn(path: Path, message: str) -> None:
    print(f"Warning: {path}: {message}", file=sys.stderr)


def _read_parquet(path: Path, columns: list[str]) -> pl.DataFrame | None:
    try:
        return pl.read_parquet(path, columns=columns)
    except (pl.exceptions.PolarsError, OSError) as error:
        _warn(path, f"skipping file: {error}")
        return None


def _validate(
    frame: pl.DataFrame, schema: pa.DataFrameSchema, path: Path
) -> pl.DataFrame | None:
    try:
        return schema.validate(frame, lazy=True)
    except SchemaErrors as error:
        invalid_rows = set()
        skip_file = False
        for failure in error.failure_cases.iter_rows(named=True):
            index = failure["index"]
            field = failure["column"] or "dataset"
            detail = f"{field} failed {failure['check']} (value: {failure['failure_case']!r})"
            if index is None:
                skip_file = True
                _warn(path, f"skipping file: {detail}")
            else:
                invalid_rows.add(index)
                _warn(path, f"row {index + 1}: {detail}")

        if skip_file:
            return None
        row_indices = pl.int_range(pl.len(), dtype=pl.get_index_type())
        return frame.filter(~row_indices.is_in(sorted(invalid_rows)))


def bts_file_month(path: Path) -> date | None:
    match = re.fullmatch(r"bts[_-](\d{4})[_-](\d{2})", path.stem)
    return date(int(match[1]), int(match[2]), 1) if match else None


def bts_files(
    directory: Path = RAW_DATA_PATH / "bts", *, start: date | None = None, end: date | None = None,
) -> list[Path]:
    """List monthly BTS files whose month lies in [start, end], both inclusive."""
    paths = [
        path for path in _parquet_files(directory, "*.parquet")
        if (month := bts_file_month(path)) is not None
        and (start is None or month >= start) and (end is None or month <= end)
    ]
    if not paths:
        raise FileNotFoundError(f"No monthly BTS files in {directory} for the selected months")
    return paths


def iter_bts(
    paths: list[Path], *, airports: Collection[str] | None = None,
) -> Iterator[pl.DataFrame]:
    """Yield validated monthly BTS frames with only the selected columns.

    With airports set, keep only flights departing from or arriving at them
    before validating, so rows the pipeline never uses are not validated.
    """
    for path in paths:
        frame = _read_parquet(path, BTS_COLUMNS)
        if frame is None:
            continue
        if airports is not None:
            frame = frame.filter(pl.col("Origin").is_in(airports) | pl.col("Dest").is_in(airports))
        validated = _validate(frame.select(BTS_COLUMNS), BTS_SCHEMA, path)
        if validated is not None:
            yield validated


def iter_asos(
    directory: Path = ASOS_DATA_PATH, *, stations: Collection[str] | None = None,
    years: Collection[int] | None = None,
) -> Iterator[pl.DataFrame]:
    """Yield validated station-year ASOS frames with only the selected columns."""
    for path in _parquet_files(directory, "*/*.parquet"):
        if stations is not None and path.parent.name not in stations:
            continue
        match = re.search(r"[_-](\d{4})$", path.stem)
        if years is not None and match and int(match[1]) not in years:
            continue
        frame = _read_parquet(path, ASOS_COLUMNS)
        if frame is None:
            continue
        validated = _validate(frame.select(ASOS_COLUMNS), ASOS_SCHEMA, path)
        if validated is not None:
            yield validated


def _concatenate(frames: Iterator[pl.DataFrame], schema: pa.DataFrameSchema) -> pl.DataFrame:
    empty = pl.DataFrame(schema={name: column.dtype.type for name, column in schema.columns.items()})
    return pl.concat(chain((empty,), frames), rechunk=False)


def load_bts(paths: list[Path], *, airports: Collection[str] | None = None) -> pl.DataFrame:
    """Read, validate, and concatenate monthly BTS files."""
    return _concatenate(iter_bts(paths, airports=airports), BTS_SCHEMA)


def load_asos(
    directory: Path = ASOS_DATA_PATH, *, stations: Collection[str] | None = None,
    years: Collection[int] | None = None,
) -> pl.DataFrame:
    """Read, validate, and concatenate station-year ASOS files."""
    return _concatenate(iter_asos(directory, stations=stations, years=years), ASOS_SCHEMA)


def load_runways(path: Path = RUNWAYS_PATH) -> pl.DataFrame:
    """Load the selected OurAirports CSV fields and drop invalid records."""
    types = {name: column.dtype.type for name, column in RUNWAY_SCHEMA.columns.items()}
    raw = pl.read_csv(path, columns=RUNWAY_COLUMNS, infer_schema=False)
    numeric = ("closed", "le_heading_degT", "he_heading_degT")
    # Keep an invalid token distinct from a genuinely missing heading.
    frame = raw.with_columns(
        pl.when(pl.col(name).is_not_null())
        .then(pl.col(name).cast(types[name], strict=False).fill_null(invalid))
        .otherwise(None)
        .alias(name)
        for name, invalid in zip(numeric, (-1, float("nan"), float("nan")), strict=True)
    ).select(RUNWAY_COLUMNS)
    validated = _validate(frame, RUNWAY_SCHEMA, path)
    return validated if validated is not None else pl.DataFrame(schema=types)
