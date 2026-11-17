"""Historical outcome frequencies by airline and flight number.

Fit only on each fold's training data. Unseen flights fall back to their
origin/destination route, then to the overall training frequencies when the
route also has no history. Routes use the airport codes available in the data.
"""

import numpy as np
import pandas as pd

FLIGHT_KEYS = ("Reporting_Airline", "Flight_Number_Reporting_Airline")
ROUTE_KEYS = ("Origin", "Dest")


def flight_number_baseline(train: pd.DataFrame, y_train: np.ndarray, test: pd.DataFrame,
                           n_classes: int) -> np.ndarray:
    """Historical class probabilities, shape (n_test, n_classes)."""
    onehot = pd.DataFrame(np.eye(n_classes)[y_train], index=train.index)
    overall = onehot.mean().to_numpy()

    def frequencies(keys: tuple[str, ...]) -> np.ndarray:
        train_keys = train[list(keys)].astype(str)
        historical = onehot.groupby([train_keys[k] for k in keys]).mean()
        test_keys = pd.MultiIndex.from_frame(test[list(keys)].astype(str))
        return historical.reindex(test_keys).to_numpy()

    probs = frequencies(FLIGHT_KEYS)
    by_route = frequencies(ROUTE_KEYS)
    probs = np.where(np.isnan(probs), by_route, probs)
    return np.where(np.isnan(probs), overall, probs)


# Preserve imports used by existing notebooks and scripts.
hour_carrier_baseline = flight_number_baseline
