"""Read and validate the raw flight, weather, and runway datasets."""

import re
import sys
from collections.abc import Iterator
from datetime import date, timedelta
from itertools import chain
from pathlib import Path

import pandera.polars as pa
import polars as pl
from pandera.errors import SchemaErrors

from src.utils.constants import (
    ASOS_COLUMNS, ASOS_DATA_PATH, ASOS_FIELDS, BTS_COLUMNS, RAW_DATA_PATH,
    RUNWAY_COLUMNS, RUNWAYS_PATH,
)

from .months import MONTH_OVERLAP, Month
from .preprocess.bts import BTSPreprocessor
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


def available_months(directory: Path = RAW_DATA_PATH / "bts") -> list[Month]:
    """Find output months from eligible scheduled UTC departures."""
    paths = [path for path in _parquet_files(directory, "*.parquet") if _bts_file_month(path)]
    if not paths:
        raise FileNotFoundError(f"No named monthly BTS files in {directory}")
    processor = BTSPreprocessor()
    dates = set()
    for frame in _read_bts_frames(paths):
        # Preserve the output's service-date fallback for unresolved UTC clocks.
        partition_date = pl.coalesce(pl.col("UTC_CRSDepTime").dt.date(), pl.col("FlightDate"))
        months = processor.scheduled_departures(frame).select(partition_date.dt.month_start().unique())
        dates.update(months.collect().to_series().to_list())
    if not dates:
        raise ValueError(f"No eligible flights found in {directory}")
    return [Month(day) for day in sorted(dates)]


def _bts_file_month(path: Path) -> date | None:
    match = re.fullmatch(r"bts[_-](\d{4})[_-](\d{2})", path.stem)
    return date(int(match[1]), int(match[2]), 1) if match else None


def iter_bts(directory: Path = RAW_DATA_PATH / "bts", *, month: Month | None = None) -> Iterator[pl.DataFrame]:
    """Yield validated monthly BTS frames with only the selected columns."""
    paths = _parquet_files(directory, "*.parquet")
    if month is not None:
        first = (month.start - timedelta(days=3)).replace(day=1)
        paths = [
            path for path in paths
            if (source := _bts_file_month(path)) is not None and first <= source <= month.end
        ]
    yield from _read_bts_frames(paths, month=month)


def _read_bts_frames(paths: list[Path], *, month: Month | None = None) -> Iterator[pl.DataFrame]:
    for path in paths:
        frame = _read_parquet(path, BTS_COLUMNS)
        if frame is not None and month is not None and frame.schema["FlightDate"] == pl.Date:
            # Allow for time zones and arrival/actual-departure rollover before conversion.
            frame = frame.filter(pl.col("FlightDate").is_between(
                month.start - timedelta(days=3), month.end + timedelta(days=3), closed="left"
            ))
        if frame is not None:
            validated = _validate(frame.select(BTS_COLUMNS), BTS_SCHEMA, path)
            if validated is not None:
                yield validated


def iter_asos(directory: Path = ASOS_DATA_PATH, *, month: Month | None = None) -> Iterator[pl.DataFrame]:
    """Yield validated station-year ASOS frames with only the selected columns."""
    raw_columns = ["station", "valid", *ASOS_FIELDS]
    for path in _parquet_files(directory, "*/*.parquet"):
        if month is None:
            frame = _read_parquet(path, raw_columns)
        else:
            start, end = month.utc_bounds(MONTH_OVERLAP)
            match = re.search(r"[_-](\d{4})$", path.stem)
            if match and not start.year <= int(match[1]) <= end.year:
                continue
            try:
                scan = pl.scan_parquet(path).select(raw_columns)
                dtype = scan.collect_schema()["valid"]
                if dtype == pl.Datetime("ms", "UTC"):
                    scan = scan.filter(pl.col("valid").is_between(start, end, closed="left"))
                frame = scan.collect()
            except (pl.exceptions.PolarsError, OSError) as error:
                _warn(path, f"skipping file: {error}")
                continue
        if frame is None:
            continue
        if frame.schema["p01i"] == pl.String:
            trace = (pl.col("p01i") == "T").fill_null(False)
            inches = pl.col("p01i").cast(pl.Float64, strict=False)
        else:
            # Leave the original column for Pandera to report its invalid dtype.
            trace = pl.lit(False)
            inches = pl.lit(None, dtype=pl.Float64)
        frame = frame.with_columns(
            trace.alias("trace_precip"), inches.alias("precip_inches")
        ).select(ASOS_COLUMNS)
        validated = _validate(frame, ASOS_SCHEMA, path)
        if validated is not None:
            yield validated


def _concatenate(frames: Iterator[pl.DataFrame], schema: pa.DataFrameSchema) -> pl.DataFrame:
    empty = pl.DataFrame(schema={name: column.dtype.type for name, column in schema.columns.items()})
    return pl.concat(chain((empty,), frames), rechunk=False)


def load_bts(directory: Path = RAW_DATA_PATH / "bts", *, month: Month | None = None) -> pl.DataFrame:
    """Read, validate, and concatenate all monthly BTS files."""
    return _concatenate(iter_bts(directory, month=month), BTS_SCHEMA)


def load_asos(directory: Path = ASOS_DATA_PATH, *, month: Month | None = None) -> pl.DataFrame:
    """Read, validate, and concatenate all station-year ASOS files."""
    return _concatenate(iter_asos(directory, month=month), ASOS_SCHEMA)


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
