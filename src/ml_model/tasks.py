"""Prediction targets derived from signed departure delay in minutes."""

import numpy as np

from src.utils.constants import LATE_THRESHOLD_MINUTES

# Upper bounds (exclusive) of the delay classes: under 15, 15-59, 60+ minutes.
CLASS_EDGES = (LATE_THRESHOLD_MINUTES, 60.0)
CLASS_NAMES = ("under 15", "15-59", "60+")
TASKS = ("binary", "multiclass")


def make_labels(delay_minutes: np.ndarray, task: str) -> np.ndarray:
    """binary: 1 if delay >= 15 min. multiclass: 0 under 15, 1 for 15-59, 2 for 60+."""
    delay = np.asarray(delay_minutes, dtype=float)
    if task == "binary":
        return (delay >= LATE_THRESHOLD_MINUTES).astype(int)
    if task == "multiclass":
        return np.digitize(delay, CLASS_EDGES).astype(int)
    raise ValueError(f"unknown task {task!r}; choose from {TASKS}")


def n_classes(task: str) -> int:
    return 2 if task == "binary" else len(CLASS_NAMES)
