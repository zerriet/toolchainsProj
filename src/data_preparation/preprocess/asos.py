"""Normalize ASOS reports for the target airports without inventing measurements.

Adapted from the validated legacy KPIT normalization (legacy/study/pipeline.py).
Each output row is one report as published. Nothing is forward-filled from
earlier reports. Rule-based fills are separate `_filled` columns, so the
modelling side can still see which values were measured.
"""

from collections.abc import Collection
from pathlib import Path

import polars as pl

from src.utils.constants import QUARANTINE_PATH, TARGET_AIRPORTS

from .base import STATION_TO_AIRPORT, Preprocessor

_LAYERS = range(1, 5)
_CEILING_CODES = ("BKN", "OVC", "VV")
_SKY_CODES = ("FEW", "SCT", "BKN", "OVC", "VV", "CLR", "SKC", "NSC", "NCD")
# ASOS ceilometers report clouds up to 12,000 ft, so "no ceiling layer" means
# no ceiling below that height. It is stored as 12,000 in the filled column.
UNLIMITED_CEILING_FT = 12_000.0
# Trace precipitation is a measurable-but-tiny amount. 0.001 in is an explicit
# encoding of "trace", not a measured quantity; wx_precip_trace records it.
TRACE_PRECIP_INCHES = 0.001


def _ceiling_columns() -> list[pl.Expr]:
    is_ceiling = [pl.col(f"skyc{i}").is_in(_CEILING_CODES).fill_null(False) for i in _LAYERS]
    heights = [pl.when(flag).then(pl.col(f"skyl{i}")) for i, flag in zip(_LAYERS, is_ceiling)]
    has_layer = pl.any_horizontal(*is_ceiling)
    missing_height = pl.any_horizontal(
        *[flag & pl.col(f"skyl{i}").is_null() for i, flag in zip(_LAYERS, is_ceiling)]
    )
    reported_sky = pl.any_horizontal(*[pl.col(f"skyc{i}").is_not_null() for i in _LAYERS])
    unknown = ~reported_sky | missing_height
    ceiling = pl.min_horizontal(*heights)
    return [
        has_layer.alias("wx_ceiling_layer"),
        unknown.alias("wx_ceiling_unknown"),
        pl.when(has_layer).then(ceiling).alias("wx_ceiling_ft"),
        pl.when(unknown).then(None).when(has_layer).then(ceiling)
        .otherwise(UNLIMITED_CEILING_FT).alias("wx_ceiling_ft_filled"),
    ]


def _weather_flags() -> list[pl.Expr]:
    codes = pl.col("wxcodes").str.strip_chars()
    reported = codes.is_not_null() & (codes != "")
    # A METAR with no present-weather group reports no rain, snow, thunder or
    # fog. That is the rule behind fill_null(False); wx_codes_reported keeps
    # the distinction visible.
    flag = lambda pattern: codes.str.contains(pattern).fill_null(False) & reported  # noqa: E731
    return [
        reported.alias("wx_codes_reported"),
        flag("RA|DZ").alias("wx_rain"),
        flag("SN").alias("wx_snow"),
        flag("TS").alias("wx_thunder"),
        flag("FG|BR").alias("wx_fog_mist"),
    ]


class ASOSPreprocessor(Preprocessor):
    filename = "asos_reports.parquet"

    def __init__(
        self,
        airports: Collection[str] = TARGET_AIRPORTS,
        *,
        quarantine_path: Path = QUARANTINE_PATH / "asos_conflicting_reports.parquet",
    ):
        self.airports = tuple(airports)
        self.quarantine_path = quarantine_path
        self.quarantined_rows = 0

    def transform(self, weather: pl.DataFrame) -> pl.LazyFrame:
        reports = (
            weather.with_columns(
                pl.col("station").replace(STATION_TO_AIRPORT).alias("airport"),
                # IEM pads two-letter codes: "VV " is vertical visibility.
                *[pl.col(f"skyc{i}").str.strip_chars().replace("", None) for i in _LAYERS],
            )
            .filter(pl.col("airport").is_in(self.airports))
            .unique(maintain_order=True)  # identical reports may be served twice
        )
        unknown = reports.filter(pl.any_horizontal(
            *[pl.col(f"skyc{i}").is_not_null() & ~pl.col(f"skyc{i}").is_in(_SKY_CODES) for i in _LAYERS]
        ))
        if unknown.height:
            raise ValueError(f"{unknown.height} ASOS reports have unknown sky codes; inspect before assuming clear skies")

        # Two different reports at one station and minute cannot both be right.
        # Quarantine all of them instead of averaging or picking one.
        conflicting = pl.struct("station", "valid").is_duplicated()
        conflicts = reports.filter(conflicting)
        self.quarantined_rows = conflicts.height
        if conflicts.height:
            self.quarantine_path.parent.mkdir(parents=True, exist_ok=True)
            conflicts.sort("station", "valid").write_parquet(self.quarantine_path)
        reports = reports.filter(~conflicting)

        precip = pl.col("p01i").str.strip_chars()
        return (
            reports.lazy()
            .with_columns(
                (precip == "T").fill_null(False).alias("wx_precip_trace"),
                pl.when(precip == "T").then(TRACE_PRECIP_INCHES)
                .otherwise(precip.cast(pl.Float64, strict=False)).alias("wx_p01i"),
                pl.coalesce("gust", "sknt").alias("wx_gust_filled"),
                *_ceiling_columns(),
                *_weather_flags(),
            )
            .select(
                "airport", "station", pl.col("valid").alias("wx_valid_utc"),
                *[pl.col(name).alias(f"wx_{name}") for name in ("tmpf", "dwpf", "drct", "sknt", "gust", "vsby")],
                "wx_gust_filled", "wx_p01i", "wx_precip_trace",
                "wx_ceiling_ft", "wx_ceiling_ft_filled", "wx_ceiling_layer", "wx_ceiling_unknown",
                pl.col("wxcodes").alias("wx_codes"), "wx_codes_reported",
                "wx_rain", "wx_snow", "wx_thunder", "wx_fog_mist",
            )
            .sort("airport", "wx_valid_utc")
        )
