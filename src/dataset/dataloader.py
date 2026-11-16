"""Read model-ready batches from the feature table, for mini-batch models such as an MLP."""

from collections.abc import Iterator, Sequence
from random import Random

import polars as pl
import pyarrow.parquet as pq

from src.utils.constants import SCHEDULED_DEPARTURE, TARGET

from .common import FlightDelayBatch
from .flight_delay import FlightDelayDataset, _utc


class FlightDelayDataLoader:
    """Iterate over aligned Polars (X, y) batches from a dataset's time window.

    The default order is chronological. Shuffling permutes row groups and then
    rows within windows of up to shuffle_batches batches, so it only reorders
    rows inside the dataset's window (one fold's training months); it never
    mixes months across a fold boundary. A fixed seed and epoch reproduce the
    same order for the same file and loader settings.
    """

    def __init__(
        self,
        dataset: FlightDelayDataset,
        *,
        batch_size: int = 1024,
        shuffle: bool = False,
        seed: int | None = None,
        drop_last: bool = False,
        columns: Sequence[str] | None = None,
        shuffle_batches: int = 32,
    ) -> None:
        if batch_size <= 0 or shuffle_batches <= 0:
            raise ValueError("batch_size and shuffle_batches must be positive.")

        self._columns = tuple(columns) if columns is not None else dataset.columns
        if not self._columns or len(set(self._columns)) != len(self._columns):
            raise ValueError("Select at least one feature column with no duplicates.")
        unknown = set(self._columns).difference(dataset.columns)
        if unknown:
            raise ValueError(f"Columns unavailable as model features: {sorted(unknown)}")

        self.dataset = dataset
        self.batch_size = batch_size
        self.shuffle = shuffle
        self.seed = seed
        self.drop_last = drop_last
        self.shuffle_batches = shuffle_batches
        self._epoch = 0

    def set_epoch(self, epoch: int) -> None:
        """Change the shuffle order for the next iterator."""
        if epoch < 0:
            raise ValueError("epoch must be non-negative.")
        self._epoch = epoch

    def __len__(self) -> int:
        rows = self.dataset.y.select(pl.len()).collect().item()
        full_batches, remainder = divmod(rows, self.batch_size)
        return full_batches + int(bool(remainder) and not self.drop_last)

    def _in_window(self, frame: pl.DataFrame) -> pl.DataFrame:
        departure = pl.col(SCHEDULED_DEPARTURE)
        if self.dataset.start is not None:
            frame = frame.filter(departure >= _utc(self.dataset.start))
        if self.dataset.end is not None:
            frame = frame.filter(departure < _utc(self.dataset.end))
        return frame

    def __iter__(self) -> Iterator[FlightDelayBatch]:
        epoch_seed = None if self.seed is None else f"{self.seed}:{self._epoch}"
        random = Random(epoch_seed) if self.shuffle else None
        read_size = self.batch_size * self.shuffle_batches if self.shuffle else self.batch_size
        pending = None

        with pq.ParquetFile(self.dataset.path) as parquet:
            row_groups = list(range(parquet.num_row_groups))
            if random is not None:
                random.shuffle(row_groups)

            for record_batch in parquet.iter_batches(
                batch_size=read_size,
                row_groups=row_groups,
                columns=[*self._columns, TARGET, SCHEDULED_DEPARTURE],
            ):
                window = self._in_window(pl.from_arrow(record_batch))
                if random is not None:
                    window = window.sample(fraction=1.0, shuffle=True, seed=random.getrandbits(64))
                if pending is not None:
                    window = pl.concat([pending, window])
                    pending = None

                for batch in window.iter_slices(n_rows=self.batch_size):
                    if batch.height < self.batch_size:
                        pending = batch  # carry a short slice into the next read
                        break
                    yield FlightDelayBatch(X=batch.select(self._columns), y=batch[TARGET])

        if pending is not None and pending.height and not self.drop_last:
            yield FlightDelayBatch(X=pending.select(self._columns), y=pending[TARGET])
