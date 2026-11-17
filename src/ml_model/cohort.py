"""Identify evaluation flights and reject silently clipped or mixed cohorts."""

import hashlib
import json
from pathlib import Path

import pandas as pd

from src.utils.cli import PipelineError

FLIGHT_KEY = ("FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline",
              "Origin", "Dest", "UTC_CRSDepTime")


def flight_ids(df: pd.DataFrame) -> pd.Series:
    keys = df.loc[:, list(FLIGHT_KEY)].astype("string")
    values = [hashlib.sha256(json.dumps(list(row), separators=(",", ":")).encode()).hexdigest()
              for row in keys.itertuples(index=False, name=None)]
    ids = pd.Series(values, index=df.index, name="flight_id")
    if ids.duplicated().any():
        raise PipelineError("duplicate flight identities in the feature table")
    return ids


def require_months(df: pd.DataFrame, first: str, last: str) -> None:
    expected = set(pd.period_range(first, last, freq="M").astype(str))
    have = set(pd.to_datetime(df["month_start"]).dt.strftime("%Y-%m"))
    missing = sorted(expected - have)
    if missing:
        raise PipelineError(f"missing evaluation months: {', '.join(missing)}; extend the data before evaluating")


def describe(pred: pd.DataFrame) -> dict:
    if "flight_id" not in pred or pred.flight_id.isna().any() or pred.flight_id.duplicated().any():
        raise PipelineError("predictions need unique, nonmissing flight_id values; rerun evaluation")
    rows = pred.sort_values("flight_id")
    payload = "\n".join(json.dumps([str(row.flight_id), str(pd.Timestamp(row.FlightDate).date()),
                                  float(row.dep_delay_minutes)], separators=(",", ":"))
                        for row in rows.itertuples())
    months = sorted(pd.to_datetime(pred.month_start).dt.strftime("%Y-%m").unique())
    return {"sha256": hashlib.sha256(payload.encode()).hexdigest(), "n_flights": len(pred),
            "test_months": months, "identity": "flight_id + service date + observed departure delay"}


def assert_same(reference: pd.DataFrame, candidate: pd.DataFrame, name: str) -> dict:
    cohort = describe(reference)
    if describe(candidate) != cohort:
        raise PipelineError(f"{name} uses a different evaluation cohort or outcomes; regenerate it from the same feature table and test range")
    return cohort


def write(path: Path, pred: pd.DataFrame) -> dict:
    cohort = describe(pred)
    path.write_text(json.dumps(cohort, indent=2) + "\n")
    return cohort
