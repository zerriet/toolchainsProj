"""Filter, consolidate, and impute ASOS observations."""

import polars as pl

from src.utils.constants import ASOS_COLUMNS

from .base import ALLOWED_AIRPORTS, STATION_TO_AIRPORT, Preprocessor

_HISTORY_FIELDS = ("tmpf", "dwpf", "sknt", "vsby")
_SCALAR_FIELDS = ("tmpf", "dwpf", "sknt", "gust", "vsby")
_CLOUD_LAYERS = tuple((f"skyc{layer}", f"skyl{layer}") for layer in range(1, 3))


def _reported_text(column: str) -> pl.Expr:
    value = pl.col(column).str.strip_chars()
    return pl.when(value != "").then(value)


def _consolidate_reports(reports: pl.LazyFrame) -> pl.LazyFrame:
    direction = pl.col("drct").filter((pl.col("sknt") != 0).fill_null(True)).radians()
    sine, cosine = direction.sin().mean(), direction.cos().mean()
    direction_mean = (
        pl.when(sine.pow(2) + cosine.pow(2) > 1e-24)
        .then((pl.arctan2(sine, cosine).degrees() + 360) % 360)
        .alias("drct")
    )
    precip_mean = pl.col("precip_inches").fill_nan(None).mean()
    trace = pl.col("trace_precip").any()
    # Sort tied modes so input row order cannot choose the category or layer.
    return (
        reports.group_by("station", "valid")
        .agg(
            pl.col(*_SCALAR_FIELDS).fill_nan(None).mean(),
            direction_mean,
            direction.count().alias("_direction_count"),
            _reported_text("wxcodes").drop_nulls().mode().sort().first().alias("wxcodes"),
            trace.alias("trace_precip"),
            precip_mean.fill_null(pl.when(trace).then(0.0)).alias("precip_inches"),
            *(
                pl.struct(cover, height)
                .filter(pl.any_horizontal(pl.col(cover, height).is_not_null()))
                .mode().sort().first().alias(cover)
                for cover, height in _CLOUD_LAYERS
            ),
        )
        .unnest([cover for cover, _ in _CLOUD_LAYERS])
    )


class ASOSPreprocessor(Preprocessor):
    filename = "asos.parquet"

    def transform(self, weather: pl.DataFrame) -> pl.LazyFrame:
        reports = _consolidate_reports(
            weather.lazy().filter(pl.col("station").replace(STATION_TO_AIRPORT).is_in(ALLOWED_AIRPORTS))
        )
        # Once the keys are unique, forward-fill only from earlier reports at the station.
        return (
            reports
            .with_columns(
                pl.col(*_HISTORY_FIELDS).forward_fill().over("station", order_by="valid"),
                pl.col("drct").forward_fill().over("station", order_by="valid").alias("drct_filled"),
            )
            .with_columns(
                pl.when((pl.col("sknt") != 0).fill_null(True)).then(
                    pl.when(pl.col("_direction_count") == 0).then(pl.col("drct_filled"))
                    .otherwise(pl.col("drct"))
                ).alias("drct"),
                pl.col("gust").fill_null(pl.col("sknt")),
                pl.col("wxcodes").fill_null("CLR"),
            )
            .select(name for name in ASOS_COLUMNS if name != "p01i")
            .sort("station", "valid")
        )
