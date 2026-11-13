"""Shared dataset types and Parquet writing helpers."""

from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, NamedTuple

import polars as pl
import pyarrow.parquet as pq

from src.utils.constants import SCHEDULED_DEPARTURE, SPLITS

Split = Literal["train", "val", "test"]


class FlightDelayData(NamedTuple):
    X: pl.DataFrame
    y: pl.Series
    metadata: pl.DataFrame


class FlightDelayBatch(NamedTuple):
    X: pl.DataFrame
    y: pl.Series


def write_splits(
    frames: list[pl.LazyFrame], ranks: tuple[int, int], split_dir: Path
) -> dict[str, int]:
    split_dir.mkdir(parents=True, exist_ok=True)
    schema = frames[0].collect_schema().to_frame(eager=True).to_arrow().schema
    counts = dict.fromkeys(SPLITS, 0)
    cutoffs = [None, None]
    seen = 0

    with TemporaryDirectory(dir=split_dir) as directory:
        staged = {name: Path(directory) / f"{name}.parquet" for name in SPLITS}
        with ExitStack() as stack:
            writers = {
                name: stack.enter_context(pq.ParquetWriter(path, schema, compression="zstd"))
                for name, path in staged.items()
            }
            for frame in frames:
                batches = frame.sort(SCHEDULED_DEPARTURE, maintain_order=True).collect_batches(
                    chunk_size=100_000, engine="streaming"
                )
                for batch in batches:
                    times = batch[SCHEDULED_DEPARTURE].cast(pl.Int64)
                    edges = [0]
                    for index, rank in enumerate(ranks):
                        if rank == 0:
                            edge = 0
                        elif rank > seen + batch.height:
                            edge = batch.height
                        else:
                            if cutoffs[index] is None:
                                cutoffs[index] = times[rank - seen - 1]
                            edge = times.search_sorted(cutoffs[index], side="right")
                        edges.append(edge)
                    edges.append(batch.height)

                    for name, start, end in zip(SPLITS, edges[:-1], edges[1:], strict=True):
                        if end > start:
                            writers[name].write_table(batch.slice(start, end - start).to_arrow())
                            counts[name] += end - start
                    seen += batch.height

        for path in staged.values():
            path.replace(split_dir / path.name)
    return counts
