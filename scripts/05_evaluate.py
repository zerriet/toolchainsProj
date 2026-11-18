"""Score the frozen models once on the held-out test months.

  uv run python scripts/05_evaluate.py --task binary
  uv run python scripts/05_evaluate.py --task multiclass

Settings come from results/selection.json (chosen on 2024 only). Each test
month is predicted by models trained on every earlier month whose labels were
already known (src/ml_model/folds.py). For each cumulative tier (t1..t4) and the
leaky control we fit logistic regression and gradient-boosted trees, next to
the hour x carrier baseline.

Writes results/<task>/predictions.parquet, fold_metrics.csv, summary.csv and
one MLflow run per model, tagged with the data manifest.
"""

import argparse
import hashlib
import json
import sys
import warnings
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dataset import tier_columns
from src.ml_model.baselines import hour_carrier_baseline
from src.ml_model.cohort import require_months, write as write_cohort
from src.ml_model.folds import load_table, monthly_folds
from src.ml_model.metrics import day_bootstrap, scores
from src.ml_model.models import make_hgb, make_lr
from src.ml_model.parallel import run_parallel
from src.ml_model.tasks import load_selection, make_labels, n_classes
from src.utils.cli import run
from src.utils.constants import FEATURE_TIERS, MANIFEST_PATH, TARGET

ROOT = Path(__file__).resolve().parents[1]
TIER_NAMES = list(FEATURE_TIERS)  # t1_schedule, t2_airport_today, t3_inbound, t4_weather


def feature_sets() -> dict[str, list[str]]:
    sets = {name: list(tier_columns(i + 1)) for i, name in enumerate(TIER_NAMES)}
    sets["t4_LEAKY"] = list(tier_columns(4, leaky=True))
    return sets


def run_fold(df, fold, task, selection):
    y = make_labels(df[TARGET].to_numpy(), task)
    tr, te = fold.train_index, fold.test_index
    out = {"baseline": hour_carrier_baseline(df.loc[tr], y[tr], df.loc[te], n_classes(task))}
    for name, cols in feature_sets().items():
        X_tr, X_te = df.loc[tr, cols], df.loc[te, cols]
        out[f"lr__{name}"] = make_lr(cols, **selection["lr"]).fit(X_tr, y[tr]).predict_proba(X_te)
        out[f"hgb__{name}"] = make_hgb(**selection["hgb"]).fit(X_tr, y[tr]).predict_proba(X_te)
    return fold, out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=("binary", "multiclass"), required=True)
    ap.add_argument("--first", default="2025-01")
    ap.add_argument("--last", default="2026-08", help="last test month; missing months are an error")
    ap.add_argument("--n-boot", type=int, default=200)
    ap.add_argument("--jobs", type=int, default=None,
                    help="parallel workers (default: sized to this machine and the number of folds)")
    ap.add_argument("--threads-per-job", type=int, default=None,
                    help="threads per worker (default: usable cores // workers)")
    args = ap.parse_args()

    selection = load_selection(args.task)
    out_dir = ROOT / "results" / args.task
    out_dir.mkdir(parents=True, exist_ok=True)

    df = load_table()
    require_months(df, args.first, args.last)
    folds = monthly_folds(df, args.first, args.last)
    y_all = make_labels(df[TARGET].to_numpy(), args.task)
    print(f"{args.task}: {len(folds)} test months {folds[0].test_month} .. {folds[-1].test_month}; "
          f"selection {selection}")

    warnings.simplefilter("ignore")
    # Largest training sets (latest test months) first, so no long fold runs alone at the end.
    results = run_parallel(run_fold, [(df, f, args.task, selection) for f in folds],
                           n_jobs=args.jobs, threads_per_job=args.threads_per_job,
                           cost=lambda job: len(job[1].train_index))

    # Pooled predictions, one row per test flight.
    test_idx = np.concatenate([f.test_index for f, _ in results])
    models = list(results[0][1])
    probs = {m: np.vstack([o[m] for _, o in results]) for m in models}
    pred = df.loc[test_idx, ["flight_id", "FlightDate", "month_start", "sched_hour_local", TARGET]].copy()
    pred["y"] = y_all[test_idx]
    for m in models:
        for c in range(probs[m].shape[1]):
            pred[f"{m}__p{c}"] = probs[m][:, c]
    pred.to_parquet(out_dir / "predictions.parquet")
    write_cohort(out_dir / "cohort.json", pred)

    y = pred["y"].to_numpy()
    days = pred["FlightDate"].astype(str).to_numpy()
    morning = pred["sched_hour_local"].astype(int).to_numpy() < 9
    months = pred["month_start"].to_numpy()

    # Month-by-month scores: the spread is the honest error bar.
    fold_rows = [{"test_month": str(pd.Timestamp(mo).date()), "model": m, **scores(y[sel], probs[m][sel])}
                 for mo in np.unique(months) for sel in [months == mo] for m in models]
    folds_df = pd.DataFrame(fold_rows)
    folds_df.to_csv(out_dir / "fold_metrics.csv", index=False)

    key = "roc_auc" if args.task == "binary" else "log_loss"
    boot_metrics = ["roc_auc", "brier"] if args.task == "binary" else ["log_loss", "roc_auc_60+"]
    summary = []
    for m in models:
        row = {"model": m, **scores(y, probs[m])}
        for name, sel in (("before_9am", morning), ("after_9am", ~morning)):
            s = scores(y[sel], probs[m][sel])
            row[f"{key}_{name}"] = s[key]
            if args.task == "multiclass":
                row[f"roc_auc_late15_{name}"] = s["roc_auc_late15"]
        f = folds_df[folds_df.model == m][key]
        row[f"{key}_fold_mean"], row[f"{key}_fold_sd"] = f.mean(), f.std()
        if m.startswith("hgb") or m == "lr__t4_weather":
            for metric in boot_metrics:
                lo, hi = day_bootstrap(days, y, probs[m], probs["baseline"], metric, args.n_boot)
                row[f"d_{metric}_lo"], row[f"d_{metric}_hi"] = lo, hi
        summary.append(row)
    summary = pd.DataFrame(summary)
    summary.to_csv(out_dir / "summary.csv", index=False)
    log_mlflow(summary, args.task, folds, selection)
    print_summary(summary, args.task)
    print(f"\nwrote {out_dir}/predictions.parquet, fold_metrics.csv, summary.csv")


def log_mlflow(summary: pd.DataFrame, task: str, folds, selection: dict) -> None:
    """One MLflow run per model, tagged with the data manifest hash."""
    manifest = json.loads(MANIFEST_PATH.read_text()) if MANIFEST_PATH.is_file() else {}
    data_hash = hashlib.sha256(json.dumps(manifest, sort_keys=True, default=str).encode()).hexdigest()[:16]
    mlflow.set_tracking_uri(f"sqlite:///{ROOT / 'mlflow.db'}")
    mlflow.set_experiment(f"pit-delay-{task}")
    for row in summary.to_dict("records"):
        with mlflow.start_run(run_name=row["model"]):
            mlflow.log_params({"task": task, "model": row["model"].split("__")[0],
                               "features": row["model"].split("__")[-1],
                               "test_months": f"{folds[0].test_month}..{folds[-1].test_month}",
                               "selection": json.dumps(selection, sort_keys=True),
                               "data_manifest_sha256": data_hash,
                               "git_commit": str(manifest.get("git", manifest.get("git_commit", "")))[:80]})
            # MLflow metric names may not contain "+", so "60+" becomes "60plus".
            mlflow.log_metrics({k.replace("+", "plus"): float(v) for k, v in row.items()
                                if k != "model" and isinstance(v, (int, float)) and np.isfinite(v)})


def print_summary(summary: pd.DataFrame, task: str) -> None:
    cols = ([c for c in ["model", "n", "pos_rate", "roc_auc", "pr_auc", "brier", "log_loss",
                         "roc_auc_before_9am", "roc_auc_after_9am", "roc_auc_fold_sd",
                         "d_roc_auc_lo", "d_roc_auc_hi"] if c in summary]
            if task == "binary" else
            [c for c in ["model", "log_loss", "brier", "roc_auc_late15", "roc_auc_15-59",
                         "roc_auc_60+", "pr_auc_15-59", "pr_auc_60+", "macro_pr_auc",
                         "log_loss_fold_sd", "d_log_loss_lo", "d_log_loss_hi"] if c in summary])
    with pd.option_context("display.width", 250, "display.max_columns", 30,
                           "display.float_format", "{:.4f}".format):
        print(summary[cols].to_string(index=False))


if __name__ == "__main__":
    run(main)
