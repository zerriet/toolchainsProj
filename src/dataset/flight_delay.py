"""Supervised departure-delay data at the two-hour prediction cutoff."""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl

from src.utils.constants import (
    FEATURE_TIERS, FEATURES_PATH, LEAKY_COLUMNS, SCHEDULED_DEPARTURE, TARGET,
)

from .common import FlightDelayData


def tier_columns(tier: int = len(FEATURE_TIERS), *, leaky: bool = False) -> tuple[str, ...]:
    """Feature columns for tiers 1..tier (cumulative), optionally with the leaky set."""
    if not 1 <= tier <= len(FEATURE_TIERS):
        raise ValueError(f"tier must be between 1 and {len(FEATURE_TIERS)}")
    columns = [name for names in list(FEATURE_TIERS.values())[:tier] for name in names]
    return tuple(columns) + (LEAKY_COLUMNS if leaky else ())


def _utc(moment: date | datetime) -> datetime:
    if not isinstance(moment, datetime):
        moment = datetime(moment.year, moment.month, moment.day)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class FlightDelayDataset:
    """Read the time-sorted feature table as model inputs, labels and metadata.

    The table is not split. Pass start and end (end exclusive, compared with
    the scheduled UTC departure) to select one fold's training or test months.
    The label is signed departure delay in minutes; derive >= 15 or delay
    classes on the modelling side. X keeps native Polars types: scaling,
    imputation and encoding belong in each fold's fitted pipeline.
    """

    def __init__(
        self,
        path: Path = FEATURES_PATH,
        *,
        start: date | datetime | None = None,
        end: date | datetime | None = None,
        tier: int = len(FEATURE_TIERS),
        leaky: bool = False,
    ) -> None:
        self.path = Path(path)
        self.columns = tier_columns(tier, leaky=leaky)
        data = pl.scan_parquet(self.path)
        departure = pl.col(SCHEDULED_DEPARTURE)
        if start is not None:
            data = data.filter(departure >= _utc(start))
        if end is not None:
            data = data.filter(departure < _utc(end))
        self.start, self.end = start, end
        self._data = data

    @property
    def X(self) -> pl.LazyFrame:
        return self._data.select(self.columns)

    @property
    def y(self) -> pl.LazyFrame:
        return self._data.select(TARGET)

    @property
    def metadata(self) -> pl.LazyFrame:
        return self._data.select(pl.exclude(*self.columns, TARGET))

    def months(self) -> list[date]:
        """First day of each local-service month present, in order."""
        months = self._data.select(pl.col("FlightDate").dt.month_start().unique().sort()).collect()
        return months.to_series().to_list()

    def collect(self, columns: Sequence[str] | None = None) -> FlightDelayData:
        data = self._data.collect()
        features = list(columns) if columns is not None else list(self.columns)
        return FlightDelayData(
            X=data.select(features),
            y=data[TARGET],
            metadata=data.select(pl.exclude(*features, TARGET)),
        )
