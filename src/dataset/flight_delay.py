"""Supervised departure-delay data at the two-hour prediction cutoff."""

from math import isclose
from pathlib import Path

import polars as pl

from src.utils.constants import (
    DEFAULT_RATIOS,
    FEATURE_COLUMNS,
    FEATURES_PATH,
    PROCESSED_DATA_PATH,
    SCHEDULED_DEPARTURE,
    SPLIT_DATA_PATH,
    SPLITS,
    TARGET,
)

from .common import FlightDelayData, Split, write_splits


class FlightDelayDataset:
    """Read a chronological split as model inputs, signed labels, and metadata.

    The split files store all three together to preserve row alignment.
    Use the lazy X, y, and metadata views for projected reads, or collect()
    to load the three aligned objects together. X preserves native Polars
    types so callers can choose their model's encodings.
    """

    def __init__(self, split: Split = "train", *, split_dir: Path = SPLIT_DATA_PATH) -> None:
        if split not in SPLITS:
            raise ValueError(f"Unknown split {split!r}. Choose from {SPLITS}.")
        self.path = Path(split_dir) / f"{split}.parquet"
        self._data = pl.scan_parquet(self.path)

    @property
    def X(self) -> pl.LazyFrame:
        return self._data.select(FEATURE_COLUMNS)

    @property
    def y(self) -> pl.LazyFrame:
        return self._data.select(TARGET)

    @property
    def metadata(self) -> pl.LazyFrame:
        return self._data.select(pl.exclude(*FEATURE_COLUMNS, TARGET))

    def collect(self) -> FlightDelayData:
        data = self._data.collect()
        return FlightDelayData(
            X=data.select(FEATURE_COLUMNS),
            y=data[TARGET],
            metadata=data.select(pl.exclude(*FEATURE_COLUMNS, TARGET)),
        )

    @staticmethod
    def split_processed(
        *,
        processed_dir: Path = PROCESSED_DATA_PATH,
        split_dir: Path = SPLIT_DATA_PATH,
        ratios: tuple[float, float, float] = DEFAULT_RATIOS,
    ) -> dict[str, int]:
        """Write three Parquets and return their row counts.

        Ratios are based on eligible row counts. A boundary includes all
        flights tied with its final scheduled UTC departure timestamp.
        """
        if len(ratios) != 3 or not all(ratio > 0 for ratio in ratios) or not isclose(sum(ratios), 1.0):
            raise ValueError("Provide three positive train, validation, and test ratios that sum to 1.")

        processed_dir = Path(processed_dir)
        paths = sorted(processed_dir.glob("features-????-??.parquet"))
        if not paths:
            combined_path = processed_dir / FEATURES_PATH.name
            if not combined_path.is_file():
                raise FileNotFoundError(f"No processed feature Parquets found in {processed_dir}")
            paths = [combined_path]

        frames = [
            pl.scan_parquet(path)
            .drop_nulls([SCHEDULED_DEPARTURE, "DepDelay"])
            .with_columns((pl.col("DepDelay").dt.total_nanoseconds() / 60_000_000_000).alias(TARGET))
            .drop("DepDelay")
            for path in paths
        ]
        time = pl.col(SCHEDULED_DEPARTURE)
        summaries = pl.collect_all([
            frame.select(pl.len(), time.min().alias("first"), time.max().alias("last"))
            for frame in frames
        ])
        partitions = [
            (first, last, count, frame)
            for frame, summary in zip(frames, summaries, strict=True)
            for count, first, last in summary.iter_rows()
            if count
        ]
        if not partitions:
            raise ValueError("No flights have both a scheduled UTC departure and a departure delay.")

        partitions.sort(key=lambda partition: partition[0])
        ordered_frames = [frame for _, _, _, frame in partitions]
        total = sum(count for _, _, count, _ in partitions)
        if any(left[1] >= right[0] for left, right in zip(partitions, partitions[1:])):
            # Monthly pipeline outputs have disjoint UTC ranges. If input
            # ranges overlap, sort their union to preserve global chronology.
            ordered_frames = [pl.concat(ordered_frames)]

        ranks = (int(total * ratios[0]), int(total * sum(ratios[:2])))
        return write_splits(ordered_frames, ranks, Path(split_dir))
