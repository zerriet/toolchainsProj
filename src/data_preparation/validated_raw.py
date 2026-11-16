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

from src.utils.cli import PipelineError, relative
from src.utils.constants import (
    ASOS_COLUMNS, ASOS_DATA_PATH, BTS_COLUMNS, RAW_DATA_PATH, RUNWAY_COLUMNS, RUNWAYS_PATH,
)

from .schema import ASOS_SCHEMA, BTS_SCHEMA, RUNWAY_SCHEMA


def _parquet_files(directory: Path, pattern: str) -> list[Path]:
    paths = sorted(directory.glob(pattern))
    if not paths:
        raise PipelineError(f"no Parquet files matching {pattern!r} in {relative(directory)}: "
                            "run scripts/01_download.py first")
    return paths


def _warn(path: Path, message: str) -> None:
    print(f"Warning: {path}: {message}", file=sys.stderr)


def _read_parquet(path: Path, columns: list[str]) -> pl.DataFrame:
    # A file that cannot be read would silently remove a month or a year of
    # data, so it stops the run instead of being skipped.
    try:
        missing = [name for name in columns if name not in pl.read_parquet_schema(path)]
        if missing:
            raise PipelineError(f"{relative(path)} lacks columns {missing}: it was saved by an older "
                                "downloader; rerun scripts/01_download.py for that source")
        return pl.read_parquet(path, columns=columns)
    except (pl.exceptions.PolarsError, OSError) as error:
        first_line = str(error).splitlines()[0] if str(error) else type(error).__name__
        raise PipelineError(f"cannot read {relative(path)} ({first_line}); it may be incomplete or "
                            "corrupt: delete it and rerun scripts/01_download.py") from error


def _validate(frame: pl.DataFrame, schema: pa.DataFrameSchema, path: Path) -> pl.DataFrame:
    """Block on whole-file failures (wrong columns or types); warn and drop
    individual failing rows. Quarantining those rows is planned (phase 6)."""
    try:
        return schema.validate(frame, lazy=True)
    except SchemaErrors as error:
        invalid_rows = set()
        file_failures = []
        for failure in error.failure_cases.iter_rows(named=True):
            index = failure["index"]
            field = failure["column"] or "dataset"
            detail = f"{field} failed {failure['check']} (value: {failure['failure_case']!r})"
            if index is None:
                file_failures.append(detail)
            else:
                invalid_rows.add(index)
                _warn(path, f"row {index + 1}: {detail}")

        if file_failures:
            raise PipelineError(f"{relative(path)} is not usable: {'; '.join(file_failures[:3])}") from None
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
    if start is not None and end is not None:
        # A missing month would silently leave a hole in the folds.
        found = {bts_file_month(path) for path in paths}
        wanted, month = [], start
        while month <= end:
            wanted.append(month)
            month = date(month.year + month.month // 12, month.month % 12 + 1, 1)
        if missing := [m for m in wanted if m not in found]:
            shown = ", ".join(f"{m:%Y-%m}" for m in missing[:6]) + (" ..." if len(missing) > 6 else "")
            raise PipelineError(
                f"{len(missing)} BTS month(s) missing from {relative(directory)}: {shown}. Download "
                f"them (scripts/01_download.py --source bts --start {missing[0]:%Y-%m} "
                f"--end {missing[-1]:%Y-%m}) or narrow --start/--end")
    if not paths:
        raise PipelineError(f"no monthly BTS files in {relative(directory)} for the selected months")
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
        if airports is not None:
            frame = frame.filter(pl.col("Origin").is_in(airports) | pl.col("Dest").is_in(airports))
        yield _validate(frame.select(BTS_COLUMNS), BTS_SCHEMA, path)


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
        yield _validate(frame.select(ASOS_COLUMNS), ASOS_SCHEMA, path)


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
    return _validate(frame, RUNWAY_SCHEMA, path)
