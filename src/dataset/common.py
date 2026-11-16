"""Shared dataset types."""

from typing import NamedTuple

import polars as pl


class FlightDelayData(NamedTuple):
    X: pl.DataFrame
    y: pl.Series
    metadata: pl.DataFrame


class FlightDelayBatch(NamedTuple):
    X: pl.DataFrame
    y: pl.Series
