"""Tests for the modelling side: labels, fold boundaries, baseline fallbacks, metrics."""

import numpy as np
import pandas as pd
import pytest

from src.ml_model.baselines import hour_carrier_baseline
from src.ml_model.folds import monthly_folds
from src.ml_model.metrics import brier, scores
from src.ml_model.tasks import make_labels


def test_labels_at_class_edges():
    delay = np.array([-5, 0, 14, 14.9, 15, 59, 59.9, 60, 600])
    assert make_labels(delay, "binary").tolist() == [0, 0, 0, 0, 1, 1, 1, 1, 1]
    assert make_labels(delay, "multiclass").tolist() == [0, 0, 0, 0, 1, 1, 1, 2, 2]
    with pytest.raises(ValueError):
        make_labels(delay, "regression")


def _frame():
    utc = lambda s: pd.Timestamp(s, tz="UTC")
    rows = [
        # an early January flight: label known long before February
        ("2024-01-10", utc("2024-01-10 12:00"), utc("2024-01-10 10:00"), utc("2024-01-10 12:20")),
        # last evening of January, departed 7 h late: label known after February's first cutoff
        ("2024-01-31", utc("2024-02-01 03:00"), utc("2024-02-01 01:00"), utc("2024-02-01 10:10")),
        # first February flight: cutoff 2024-02-01 09:00 UTC
        ("2024-02-01", utc("2024-02-01 11:00"), utc("2024-02-01 09:00"), utc("2024-02-01 11:10")),
    ]
    df = pd.DataFrame(rows, columns=["FlightDate", "UTC_CRSDepTime", "cutoff_utc", "label_known_utc"])
    df["month_start"] = pd.to_datetime(df["FlightDate"]).dt.to_period("M").dt.to_timestamp()
    return df


def test_fold_drops_training_rows_whose_label_was_not_known_yet():
    (fold,) = monthly_folds(_frame(), "2024-02", "2024-02")
    assert fold.test_index.tolist() == [2]
    assert fold.train_index.tolist() == [0]  # row 1 departed after February's first cutoff


def test_baseline_falls_back_to_carrier_then_overall():
    train = pd.DataFrame({"sched_hour_local": [8, 8, 9], "Reporting_Airline": ["AA", "AA", "DL"]})
    y = np.array([1, 0, 1])
    test = pd.DataFrame({"sched_hour_local": [8, 10, 7], "Reporting_Airline": ["AA", "AA", "UA"]})
    p = hour_carrier_baseline(train, y, test, 2)[:, 1]
    assert p.tolist() == pytest.approx([0.5, 0.5, 2 / 3])


def test_multiclass_scores_imply_late_probability():
    y = np.array([0, 1, 2, 0])
    probs = np.array([[.8, .1, .1], [.2, .6, .2], [.1, .2, .7], [.7, .2, .1]])
    s = scores(y, probs)
    assert s["roc_auc_late15"] == 1.0
    assert brier(y, probs) == pytest.approx(np.mean(np.sum((probs - np.eye(3)[y]) ** 2, axis=1)))
