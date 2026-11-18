"""Timetable baseline: outcome frequencies per (scheduled local hour x carrier).

This is what someone reading only the timetable would predict. It is fitted on
the training months of each fold. A cell never seen in training falls back to
the carrier's frequencies, then to the overall frequencies.
"""

import numpy as np
import pandas as pd

KEYS = ("sched_hour_local", "Reporting_Airline")


def hour_carrier_baseline(train: pd.DataFrame, y_train: np.ndarray, test: pd.DataFrame,
                          n_classes: int) -> np.ndarray:
    """Class probabilities for the test rows, shape (n_test, n_classes)."""
    onehot = pd.DataFrame(np.eye(n_classes)[y_train], index=train.index)
    keys = train[list(KEYS)].astype(str)
    cell = onehot.groupby([keys[k] for k in KEYS]).mean()
    carrier = onehot.groupby(keys["Reporting_Airline"]).mean()
    overall = onehot.mean().to_numpy()

    test_keys = test[list(KEYS)].astype(str)
    idx = pd.MultiIndex.from_frame(test_keys)
    probs = cell.reindex(idx).to_numpy()
    by_carrier = carrier.reindex(test_keys["Reporting_Airline"]).to_numpy()
    probs = np.where(np.isnan(probs), by_carrier, probs)
    probs = np.where(np.isnan(probs), overall, probs)
    return probs
