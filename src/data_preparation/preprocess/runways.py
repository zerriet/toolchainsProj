"""Filter open runway headings for allowed airports."""

import airportsdata
import polars as pl

from .base import ALLOWED_AIRPORTS, Preprocessor

_RUNWAY_END = r"^(?:0[1-9]|[12][0-9]|3[0-6])[LCR]?$"


class RunwaysPreprocessor(Preprocessor):
    filename = "runways.parquet"

    def transform(self, runways: pl.DataFrame) -> pl.LazyFrame:
        airports = airportsdata.load("IATA")
        ident_to_airport = {
            airports[airport]["icao"]: airport for airport in ALLOWED_AIRPORTS if airport in airports
        }
        ident_to_airport["KPBI"] = "PBI"  # BTS's historical Palm Beach code.
        # ECP's airport planning report gives 159° true for runway 16.
        # https://marketing.chacompanies.com/ecp/ECP-Demand-Capacity-DRAFT.pdf
        panama_city = (pl.col("airport_ident") == "KECP") & (pl.col("le_ident") == "16") & (
            pl.col("he_ident") == "34"
        )
        return (
            runways.lazy()
            .filter(
                (pl.col("closed") == 0)
                & pl.any_horizontal(pl.col("le_ident", "he_ident").str.contains(_RUNWAY_END))
            )
            .with_columns(pl.col("airport_ident").replace(ident_to_airport).alias("Origin"))
            .filter(pl.col("Origin").is_in(ALLOWED_AIRPORTS))
            .with_columns(
                pl.when(panama_city).then(pl.col(field).fill_null(heading))
                .otherwise(pl.col(field)).alias(field)
                for field, heading in (("le_heading_degT", 159.0), ("he_heading_degT", 339.0))
            )
            .with_columns(pl.len().over("Origin").alias("open_runway_count"))
            .unpivot(
                on=["le_heading_degT", "he_heading_degT"],
                index=["Origin", "open_runway_count"],
                value_name="runway_heading",
            )
            .unique()
        )
