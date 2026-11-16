"""Prediction targets derived from signed departure delay in minutes."""

import json
from pathlib import Path

import numpy as np

from src.utils.cli import PipelineError, require
from src.utils.constants import LATE_THRESHOLD_MINUTES, PROJECT_ROOT

SELECTION_PATH = PROJECT_ROOT / "results" / "selection.json"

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


def load_selection(task: str, path: Path = SELECTION_PATH) -> dict:
    """The settings 04_select.py chose for one task."""
    selection = json.loads(require(path, "run scripts/04_select.py first").read_text())
    if task not in selection:
        raise PipelineError(f"{path.name} has no {task!r} settings: "
                            f"run scripts/04_select.py --task {task}")
    return selection[task]
