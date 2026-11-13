"""Preprocess validated BTS, ASOS, and runway datasets."""

import polars as pl

from ..months import MONTH_OVERLAP, Month

from .asos import ASOSPreprocessor
from .base import ALLOWED_AIRPORTS, STATION_TO_AIRPORT, Preprocessor
from .bts import BTSPreprocessor
from .runways import RunwaysPreprocessor

__all__ = [
    "ALLOWED_AIRPORTS", "STATION_TO_AIRPORT", "Preprocessor",
    "preprocess_bts", "preprocess_asos", "preprocess_runways",
]


def preprocess_bts(flights: pl.DataFrame, *, month: Month | None = None) -> pl.DataFrame:
    processor = BTSPreprocessor()
    if month is None:
        return processor.run(flights)

    start, end = month.utc_bounds(MONTH_OVERLAP)
    scheduled = pl.col("UTC_CRSDepTime")
    # Include flights whose other events can contribute to the monthly windows.
    context = pl.any_horizontal(
        pl.col("UTC_CRSDepTime", "UTC_CRSArrTime", "UTC_DepTime")
        .is_between(start, end, closed="left")
    )
    undated = scheduled.is_null() & pl.col("FlightDate").is_between(
        month.start, month.end, closed="left"
    )
    result = processor.transform(flights).filter(context | undated).collect()
    return processor.save(result, output_path=month.filtered_path("bts"))


def preprocess_asos(weather: pl.DataFrame, *, month: Month | None = None) -> pl.DataFrame:
    processor = ASOSPreprocessor()
    if month is None:
        return processor.run(weather)

    start, end = month.utc_bounds(MONTH_OVERLAP)
    window = weather.filter(pl.col("valid").is_between(start, end, closed="left"))
    return processor.run(window, output_path=month.filtered_path("asos"))


def preprocess_runways(runways: pl.DataFrame) -> pl.DataFrame:
    return RunwaysPreprocessor().run(runways)
