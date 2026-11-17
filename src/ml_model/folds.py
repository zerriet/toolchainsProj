"""Rolling-origin monthly folds with an expanding training window (Lecture 8).

Fold k tests one service month. It trains on every earlier row whose label was
already known when the first prediction of the test month is made: the
earliest cutoff in the test month. A late flight on the last evening of the
previous month whose departure (plus the publication lag) falls after that
moment is left out of training, because its label did not exist yet.
"""

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd
import polars as pl

from src.utils.cli import PipelineError, require
from src.utils.constants import FEATURES_PATH, FEATURE_COLUMNS, LEAKY_COLUMNS, TARGET

# Features treated as categories. Everything else is numeric (booleans as 0/1).
CATEGORICAL = ("Reporting_Airline", "Dest", "in_status", "sched_hour_local", "weekday", "month")
_META = ("Origin", "Flight_Number_Reporting_Airline", "FlightDate", "UTC_CRSDepTime", "cutoff_utc", "label_known_utc", "DepDel15")


def load_table(path=FEATURES_PATH) -> pd.DataFrame:
    """The whole table as pandas, with model-ready categorical and numeric dtypes.

    Category levels are the sorted set of values seen anywhere in the table.
    That uses no labels, and it keeps codes identical across folds.
    """
    columns = [*_META, TARGET, *FEATURE_COLUMNS, *LEAKY_COLUMNS]
    require(path, "run scripts/01_download.py and scripts/02_prepare_data.py")
    frame = pl.read_parquet(path, columns=columns)
    frame = frame.with_columns(pl.col(pl.Boolean).cast(pl.Float64))
    df = frame.to_pandas()
    for name in CATEGORICAL:
        values = df[name].astype("string")
        df[name] = pd.Categorical(values, categories=sorted(values.dropna().unique()))
    df["month_start"] = pd.to_datetime(df["FlightDate"]).dt.to_period("M").dt.to_timestamp()
    df = df.sort_values("UTC_CRSDepTime", kind="stable").reset_index(drop=True)
    from .cohort import flight_ids
    df["flight_id"] = flight_ids(df)
    return df


@dataclass(frozen=True)
class Fold:
    test_month: date
    train_index: np.ndarray
    test_index: np.ndarray


def monthly_folds(df: pd.DataFrame, first: str, last: str) -> list[Fold]:
    """One fold per service month from first to last (YYYY-MM, inclusive)."""
    months = sorted(m for m in df["month_start"].unique()
                    if pd.Timestamp(first) <= m <= pd.Timestamp(last))
    if not months:
        have = df["month_start"]
        raise PipelineError(f"no rows in {first} .. {last}; the feature table covers "
                            f"{have.min():%Y-%m} .. {have.max():%Y-%m}")
    folds = []
    for month in months:
        test = df.index[df["month_start"] == month].to_numpy()
        boundary = df.loc[test, "cutoff_utc"].min()
        train = df.index[(df["month_start"] < month) & (df["label_known_utc"] < boundary)].to_numpy()
        folds.append(Fold(pd.Timestamp(month).date(), train, test))
    return folds
