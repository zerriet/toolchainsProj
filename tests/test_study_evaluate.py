"""Exercise real estimators, temporal folds, metrics and experiment artifacts."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("MPLCONFIGDIR", "/private/tmp/toolchainproj-test-mpl")
import pandas as pd
import polars as pl
from toolchainproj.study import evaluate, pipeline

# Shared tiny source records, not production data.
from test_study_pipeline import flight, legs, weather
from datetime import date


def study_fixture():
    rows = []
    for month in [1, 2, 3]:
        for day in [5, 6]:
            for i in range(12):
                delay = 20. if i % 3 == 0 else -2.
                rows.append(flight(FlightDate=date(2024, month, day),
                            Flight_Number_Reporting_Airline=f"{i:03d}", Tail_Number=f"N{i:03d}",
                            Reporting_Airline="WN" if month != 3 else "UNSEEN",
                            CRSDepTime=600 + i * 100, CRSArrTime=630 + i * 100,
                            DepTime=600 + i * 100, ArrTime=630 + i * 100,
                            DepDelay=delay, DepDel15=float(delay >= 15), ArrDelay=delay))
    rawwx = [weather(valid=f"2024-{month:02d}-{day:02d} 10:30")
             for month in [1, 2, 3] for day in [5, 6]]
    return pipeline.build(pipeline.add_utc_times(legs(*rows)),
                          pipeline.normalize_weather(pl.DataFrame(rawwx)))


class StudyEvaluationTests(unittest.TestCase):
    def test_feature_allowlist_keeps_tail_and_leaky_columns_opt_in(self):
        cols = set(sum(evaluate.feature_sets().values(), []))
        self.assertNotIn("no_same_day_pit_inbound", cols)
        self.assertFalse(any(c.startswith("in_") or c.startswith("leak_") for c in cols))
        self.assertIn("in_status", evaluate.feature_sets(True)["t3_inbound"])
        self.assertIn("t4_LEAKY", evaluate.feature_sets(True, True))

    def test_real_estimators_train_on_past_only_and_handle_new_category(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "flights.parquet"
            study_fixture().write_parquet(path)
            df = evaluate.load(path)
        sets = evaluate.feature_sets()
        first = evaluate.run_fold(df, "2024-02", sets, max_iter=2)
        changed_future = df.copy()
        changed_future.loc[changed_future.ym == "2024-03", "y"] = 1
        second = evaluate.run_fold(changed_future, "2024-02", sets, max_iter=2)
        pd.testing.assert_frame_equal(first, second)
        unseen = evaluate.run_fold(df, "2024-03", sets, max_iter=2)
        self.assertTrue(unseen.filter(regex="^lr__|^hgb__").notna().all().all())
        with self.assertRaisesRegex(ValueError, "Empty"):
            evaluate.run_fold(df, "2024-01", sets, max_iter=2)
        single = df.copy()
        single["y"] = 0
        with self.assertRaisesRegex(ValueError, "both classes"):
            evaluate.run_fold(single, "2024-03", sets, max_iter=2)

    def test_empty_single_class_metrics_and_bootstrap(self):
        self.assertTrue(pd.isna(evaluate.metrics([], [])["brier"]))
        self.assertTrue(pd.isna(evaluate.metrics([0, 0], [.2, .3])["roc_auc"]))
        pred = pd.DataFrame({"FlightDate": [date(2024, 1, 1), date(2024, 1, 2)], "y": [0, 1],
                             "baseline": [.5, .5], "model": [.2, .8]})
        result = evaluate.day_bootstrap(pred, "model", 10)
        self.assertLess(result["d_brier_hi"], 0)

    def test_evaluation_refuses_stale_pipeline_manifest_and_missing_test_month(self):
        from toolchainproj.study.provenance import write_manifest
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            source = directory / "flights.parquet"
            study_fixture().write_parquet(source)
            manifest_path = directory / "manifest.json"
            config = {"months": [[2024, 1], [2024, 2], [2024, 3], [2024, 4]]}
            write_manifest(manifest_path, [], config, [source])
            args = ["--input", str(source), "--output-dir", str(directory / "results"), "--test-from", "2024-02"]
            with self.assertRaisesRegex(ValueError, "coverage mismatch"):
                evaluate.main(args)
            study_fixture().head(1).write_parquet(source)
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                evaluate.main(args)

    def test_evaluation_cli_records_actual_mlflow_and_provenance(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            source = directory / "flights.parquet"
            output = directory / "results"
            study_fixture().write_parquet(source)
            # Two months, real preprocessing/estimators, local MLflow (no mocks).
            with contextlib.redirect_stdout(io.StringIO()):
                evaluate.main(["--input", str(source), "--output-dir", str(output),
                               "--test-from", "2024-02", "--folds", "1", "--max-iter", "2", "--n-boot", "5"])
            manifest = json.loads((output / "evaluation_manifest.json").read_text())
            self.assertEqual(manifest["config"]["folds"][0]["train_months"], ["2024-01"])
            self.assertIn(str(source.resolve()), manifest["inputs"])
            self.assertTrue(manifest["code"]["source_sha256"])
            self.assertEqual(len(manifest["outputs"]), 4)
            self.assertTrue((output / "mlflow.db").exists())
            runs = evaluate.mlflow.search_runs(experiment_ids=[evaluate.mlflow.get_experiment_by_name(
                "pit-delay-rolling-origin-integrated").experiment_id])
            self.assertEqual(len(runs), 7)  # baseline + three feature sets x two models
            client = evaluate.mlflow.MlflowClient()
            self.assertIn("evaluation_manifest.json", [item.path for item in client.list_artifacts(runs.iloc[0].run_id)])


if __name__ == "__main__":
    unittest.main()
