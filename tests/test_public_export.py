"""The public dashboard export publishes aggregates only, never flight rows."""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.utils.cli import PipelineError


def load_script():
    spec = importlib.util.spec_from_file_location("export10", Path(__file__).parents[1] / "scripts" / "10_export_dashboard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_curves_match_hand_checked_cases():
    script = load_script()
    y, p = np.array([0, 0, 1, 1]), np.array([0.1, 0.4, 0.35, 0.8])
    assert script.roc_points(y, p) == [[0, 0], [0, 0.5], [0.5, 0.5], [0.5, 1], [1, 1]]
    bins = script.calibration_bins(np.arange(100) % 2, np.linspace(0, 1, 100))
    assert [b[2] for b in bins] == [10] * 10


def test_small_slices_are_counted_but_not_scored(monkeypatch):
    script = load_script()
    rng = np.random.default_rng(0)
    n = 600
    pred = pd.DataFrame({"y": (rng.random(n) < 0.2).astype(int), "sched_hour_local": rng.integers(5, 23, n),
                         "month_start": pd.to_datetime(["2025-01-01"] * n), "baseline__p1": rng.random(n)})
    table = pd.DataFrame({"Reporting_Airline": ["WN"] * (n - 50) + ["F9"] * 50, "in_status": ["arrived"] * n,
                          "first_flight_of_day": [0] * n, **{k: [0] * n for k in script.WEATHER_FLAGS}})
    monkeypatch.setattr(script, "load_table", lambda: table)
    monkeypatch.setattr(script, "CURVE_MODELS", ("baseline",))
    monkeypatch.setattr(script, "CALIBRATION_MODELS", ("baseline",))
    slices = {(s["dimension"], s["value"]): s for s in script.explore_slices(pred, ["baseline"])["slices"]}
    assert "metrics" in slices[("carrier", "WN")]
    assert slices[("carrier", "F9")]["n"] == 50 and "metrics" not in slices[("carrier", "F9")]
    assert "roc" not in slices[("weather", "bad")]  # no flights at all


def test_public_mode_refuses_to_overwrite_the_local_deck_data(monkeypatch):
    script = load_script()
    monkeypatch.setattr(sys, "argv", ["10_export_dashboard.py", "--public"])
    with pytest.raises(PipelineError, match="own folder"):
        script.main()
