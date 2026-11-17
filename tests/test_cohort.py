"""Cohort equality means identical flight identities and observed outcomes."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.ml_model.cohort import assert_same, describe, flight_ids, require_months
from src.utils.cli import PipelineError


def predictions():
    return pd.DataFrame({"flight_id": ["a", "b", "c"],
                         "FlightDate": pd.to_datetime(["2025-01-02", "2025-01-02", "2025-02-01"]),
                         "month_start": pd.to_datetime(["2025-01-01", "2025-01-01", "2025-02-01"]),
                         "dep_delay_minutes": [0., 30., 60.], "y": [0, 1, 1]})


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[1] / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cohort_accepts_reordering_and_task_labels_but_not_different_flights_or_delays():
    ref = predictions()
    candidate = ref.iloc[::-1].copy()
    candidate["y"] = [2, 1, 0]
    assert assert_same(ref, candidate, "multiclass") == describe(ref)
    for col, value in [("flight_id", "other"), ("dep_delay_minutes", 5.)]:
        changed = ref.copy()
        changed.loc[0, col] = value
        with pytest.raises(PipelineError, match="different evaluation cohort"):
            assert_same(ref, changed, "candidate")
    with pytest.raises(PipelineError, match="different evaluation cohort"):
        assert_same(ref, ref.iloc[:2], "sampled LLM")
    with pytest.raises(PipelineError, match="unique"):
        describe(pd.concat([ref, ref.iloc[:1]]))


def test_missing_months_are_rejected_instead_of_silently_clipped():
    require_months(predictions(), "2025-01", "2025-02")
    with pytest.raises(PipelineError, match="2025-03"):
        require_months(predictions(), "2025-01", "2025-03")


def test_identity_distinguishes_same_date_same_delay_flights():
    frame = pd.DataFrame({"FlightDate": ["2025-01-01"] * 2, "Reporting_Airline": ["AA"] * 2,
                          "Flight_Number_Reporting_Airline": ["1", "2"], "Origin": ["PIT"] * 2,
                          "Dest": ["JFK"] * 2, "UTC_CRSDepTime": ["2025-01-01T12:00Z"] * 2})
    assert flight_ids(frame).nunique() == 2
    with pytest.raises(PipelineError, match="duplicate"):
        flight_ids(pd.concat([frame, frame.iloc[:1]]))


def test_full_llm_plan_uses_every_fold_row_in_both_tasks():
    from src.ml_model.folds import Fold
    from datetime import date
    script = load_script("08_llm_icl")
    df = pd.DataFrame({"dep_delay_minutes": [0., 30., 90., 0., 40., 70.],
                       "month_start": pd.to_datetime(["2024-12-01"] * 3 + ["2025-01-01"] * 3)})
    fold = Fold(date(2025, 1, 1), np.array([0, 1, 2]), np.array([3, 4, 5]))
    for task in ("binary", "multiclass"):
        plan = script.plan(df, [fold], None, 0, task)
        assert plan[0]["test"].tolist() == [3, 4, 5]
        assert len(script.plan(df, [fold], 2, 0, task)[0]["test"]) == 2


def test_full_llm_completion_checks_actual_row_identity_not_just_count():
    script = load_script("09_llm_results")
    rec = pd.DataFrame([{"config": "llm", "model": "gemma4:26b", "think": "off", "k": 0,
                         "p": .3, "forced": False, "wall_s": 1., "output_tokens": 2,
                         "prompt_tokens": 30, "row": row} for row in (1, 2, 9)])
    cfg = {"months": ["2025-01"], "n_off": 3, "n_think": 3, "all_test_flights": True,
           "test_rows": {"2025-01": [1, 2, 3]}}
    assert not script.config_stats(rec, cfg).loc["llm", "complete"]
    rec.loc[2, "row"] = 3
    assert script.config_stats(rec, cfg).loc["llm", "complete"]


def test_export_rejects_sampled_llm_and_same_size_wrong_flights(tmp_path, monkeypatch):
    script = load_script("10_export_dashboard")
    monkeypatch.setattr(script, "RESULTS", tmp_path)
    folder = tmp_path / "llm/binary"
    folder.mkdir(parents=True)
    ref = predictions()
    wrong = ref.copy()
    wrong.loc[0, "flight_id"] = "another-flight"
    wrong.to_parquet(folder / "predictions.parquet")
    with pytest.raises(PipelineError, match="different evaluation cohort"):
        script.llm(ref)
    ref.to_parquet(folder / "predictions.parquet")
    (folder.parent / "run_config.json").write_text('{"all_test_flights": false}')
    with pytest.raises(PipelineError, match="sampled or test run"):
        script.llm(ref)
    (folder.parent / "run_config.json").write_text('{"all_test_flights": true}')
    pd.DataFrame([{"model": "gemma", "n": 2}]).to_csv(folder / "summary.csv", index=False)
    with pytest.raises(PipelineError, match="subset metrics"):
        script.llm(ref)
    pd.DataFrame([{"model": "gemma", "n": 3}]).to_csv(folder / "summary.csv", index=False)
    assert script.llm(ref)["cohort"] == describe(ref)


def test_export_preserves_tail_probability_precision(monkeypatch):
    script = load_script("10_export_dashboard")
    pred = predictions()
    pred["sched_hour_local"] = 8
    pred["baseline__p1"] = [1e-8, 1 - 1e-8, .123456789]
    table = pd.DataFrame({"Reporting_Airline": ["AA"] * 3, "Dest": ["JFK"] * 3,
                          "in_status": ["none"] * 3, "first_flight_of_day": [1] * 3,
                          **{key: [0] * 3 for key in script.WEATHER_FLAGS}})
    monkeypatch.setattr(script, "load_table", lambda: table)
    exported = script.flights(pred, ["baseline"])
    assert exported["p"]["baseline"] == pred["baseline__p1"].tolist()
    assert exported["flight_id"] == ["a", "b", "c"]


def test_llm_reference_rejects_swapped_identical_date_and_delay_flights():
    from src.llm.icl import reference_probs
    from src.ml_model.folds import Fold
    from datetime import date
    df = predictions().iloc[:2].copy()
    df["dep_delay_minutes"] = 0.
    ref = df.copy()
    ref["flight_id"] = ["b", "a"]
    with pytest.raises(ValueError, match="flight identities"):
        reference_probs(df, [Fold(date(2025, 1, 1), np.array([], int), np.array([0, 1]))], ref)
