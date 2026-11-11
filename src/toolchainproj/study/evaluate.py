"""Adapted from teammate/Claude-assisted feature/full-pipeline-models@c5a8872.

Rolling-origin evaluation: baseline vs. logistic regression vs. gradient-boosted trees.

  uv run python -m toolchainproj.study.evaluate                 # all 24 test months (2024-01 .. 2025-12)
  uv run python -m toolchainproj.study.evaluate --folds 3       # quick run on the first 3 test months

Fold k trains on every month before test month k (expanding window, never shuffled).
Writes results/study/{metrics_folds.csv, metrics_summary.csv, predictions.parquet,
reliability.png}, and one MLflow run per (model, feature set) to results/study/mlflow.db.

Inbound features require --include-retrospective-inbound; deliberate leakage
requires --include-leaky. Neither is included by default.
"""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mlflow
import numpy as np
import pandas as pd
import polars as pl
from joblib import Parallel, delayed
from sklearn.calibration import calibration_curve
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .provenance import ROOT, STUDY, RESULTS, sha256, write_manifest
from .checks import check_departures
import json
from threadpoolctl import threadpool_limits
SEED = 0

CAT = ["Reporting_Airline", "Dest", "sched_hour", "weekday", "month", "in_status"]
TIERS = {
    "t1_schedule": ["sched_hour", "Reporting_Airline", "weekday", "month", "Dest",
                    "Distance"],
    "t2_pit_today": ["pit_n_sched_before", "pit_n_departed", "pit_mean_delay_departed",
                     "pit_frac_late_departed", "pit_n_waiting"],
    "t3_inbound": ["in_status", "in_known_delay", "in_sched_turn_min", "no_inbound_leg",
                    "no_same_day_pit_inbound", "in_elapsed_since_schedule_min"],
    "t4_weather": ["wx_tmpf", "wx_dwpf", "wx_sknt", "wx_gust_filled", "wx_vsby", "wx_ceiling_ft_filled", "wx_p01i",
                   "wx_snow", "wx_thunder", "wx_rain", "wx_fog_mist", "wx_ceiling_layer",
                   "wx_ceiling_unknown", "wx_precip_trace", "wx_age_minutes"],
    "t4_LEAKY": ["leak_day_frac_late", "leak_in_arr_delay", "leak_pit_n_cancelled", "leak_in_cancelled"],
}


def feature_sets(include_retrospective_inbound=False, include_leaky=False) -> dict[str, list[str]]:
    out, acc = {}, []
    for name, cols in TIERS.items():
        if name == "t3_inbound" and not include_retrospective_inbound:
            continue
        if name == "t4_LEAKY" and not include_leaky:
            continue
        acc = acc + cols
        label = name + ("_without_inbound" if name == "t4_weather" and not include_retrospective_inbound else "")
        out[label] = list(acc)
    return out


def load(path=STUDY / "clean" / "pit_departures.parquet") -> pd.DataFrame:
    frame = pl.read_parquet(path)
    check_departures(frame)
    df = frame.to_pandas()
    for c in CAT:
        df[c] = df[c].astype(str)  # category levels are learned inside each training fold
    for c in df.columns:
        if df[c].dtype == bool:
            df[c] = df[c].astype(float)
    df["y"] = df["DepDel15"].astype(int)
    df["morning"] = df["sched_hour"].astype(int) < 9
    return df


# ---------------------------------------------------------------- models
def baseline(train: pd.DataFrame, test: pd.DataFrame) -> np.ndarray:
    """Training-period delay rate by scheduled hour x carrier; falls back to carrier, then overall."""
    g = train.groupby(["sched_hour", "Reporting_Airline"], observed=True)["y"].mean()
    c = train.groupby("Reporting_Airline", observed=True)["y"].mean()
    p = pd.Series(list(zip(test["sched_hour"], test["Reporting_Airline"]))).map(g)
    p = p.fillna(test["Reporting_Airline"].reset_index(drop=True).map(c).astype(float))
    return p.fillna(train["y"].mean()).to_numpy()


def make_lr(cols: list[str]):
    cat = [c for c in cols if c in CAT]
    num = [c for c in cols if c not in CAT]
    pre = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=20), cat),
        ("num", make_pipeline(SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True), StandardScaler()), num),
    ])
    return make_pipeline(pre, LogisticRegression(max_iter=3000, C=1.0))


def make_hgb(max_iter=300):
    return HistGradientBoostingClassifier(
        learning_rate=0.05, max_iter=max_iter, max_leaf_nodes=31, min_samples_leaf=50,
        l2_regularization=1.0, categorical_features="from_dtype", early_stopping=False,
        random_state=SEED,
    )


def run_fold(df: pd.DataFrame, test_ym: str, sets: dict, max_iter=300) -> pd.DataFrame:
    train, test = df[df["ym"] < test_ym].copy(), df[df["ym"] == test_ym].copy()
    if train.empty or test.empty:
        raise ValueError(f"Empty train/test fold {test_ym}")
    if train["y"].nunique() != 2:
        raise ValueError(f"Training fold {test_ym} needs both classes")
    out = test[["FlightDate", "ym", "sched_hour", "morning", "y"]].copy()
    out["baseline"] = baseline(train, test)
    htrain, htest = train.copy(), test.copy()
    for c in CAT:
        levels = sorted(train[c].dropna().unique())
        htrain[c] = pd.Categorical(train[c], categories=levels)
        htest[c] = pd.Categorical(test[c].where(test[c].isin(levels)), categories=levels)  # unseen -> missing, not fitted on test
    # Bound native thread pools as well as fold workers for laptops/CI.
    with threadpool_limits(limits=1):
        for name, cols in sets.items():
            out[f"lr__{name}"] = make_lr(cols).fit(train[cols], train["y"]).predict_proba(test[cols])[:, 1]
            out[f"hgb__{name}"] = make_hgb(max_iter).fit(htrain[cols], train["y"]).predict_proba(htest[cols])[:, 1]
    return out


# ---------------------------------------------------------------- metrics
def metrics(y, p) -> dict:
    y, p = np.asarray(y), np.asarray(p)
    both = len(np.unique(y)) == 2
    return {"n": len(y), "pos_rate": float(np.mean(y)) if len(y) else float("nan"),
            "roc_auc": roc_auc_score(y, p) if both else float("nan"),
            "pr_auc": average_precision_score(y, p) if both else float("nan"),
            "brier": brier_score_loss(y, p) if len(y) else float("nan")}


def day_bootstrap(pred: pd.DataFrame, col: str, n_boot: int = 300) -> dict:
    """95% interval of (model - baseline) for ROC-AUC and Brier, resampling whole days."""
    if n_boot < 1:
        raise ValueError("n_boot must be positive")
    days = pred["FlightDate"].unique()
    idx = {d: np.flatnonzero(pred["FlightDate"].to_numpy() == d) for d in days}
    y, pb, pm = pred["y"].to_numpy(), pred["baseline"].to_numpy(), pred[col].to_numpy()
    rng = np.random.default_rng(SEED)
    d_auc, d_brier = [], []
    for _ in range(n_boot):
        rows = np.concatenate([idx[d] for d in rng.choice(days, len(days))])
        if len(np.unique(y[rows])) == 2:
            d_auc.append(roc_auc_score(y[rows], pm[rows]) - roc_auc_score(y[rows], pb[rows]))
        d_brier.append(np.mean((pm[rows] - y[rows]) ** 2) - np.mean((pb[rows] - y[rows]) ** 2))
    q = lambda a: np.percentile(a, [2.5, 97.5]) if len(a) else (float("nan"), float("nan"))
    (a_lo, a_hi), (b_lo, b_hi) = q(d_auc), q(d_brier)
    return {"d_auc_lo": a_lo, "d_auc_hi": a_hi, "d_brier_lo": b_lo, "d_brier_hi": b_hi}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, default=None, help="only the first N test months")
    ap.add_argument("--n-boot", type=int, default=300)
    ap.add_argument("--test-from", default="2024-01", help="first test month (YYYY-MM)")
    ap.add_argument("--input", type=Path, default=STUDY / "clean" / "pit_departures.parquet")
    ap.add_argument("--output-dir", type=Path, default=RESULTS)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--max-iter", type=int, default=300)
    ap.add_argument("--include-retrospective-inbound", action="store_true")
    ap.add_argument("--include-leaky", action="store_true")
    args = ap.parse_args(argv)
    if args.jobs < 1 or args.max_iter < 1 or args.n_boot < 1 or (args.folds is not None and args.folds < 1):
        ap.error("jobs, max-iter, n-boot and folds must be positive")
    results = args.output_dir
    results.mkdir(parents=True, exist_ok=True)

    pipeline_manifest = args.input.with_name("manifest.json")
    if pipeline_manifest.exists():
        upstream = json.loads(pipeline_manifest.read_text())
        for name, digest in upstream["outputs"].items():
            if not Path(name).is_file() or sha256(Path(name)) != digest:
                raise ValueError(f"Upstream output checksum mismatch: {name}")
        if upstream["outputs"].get(str(args.input.resolve())) != sha256(args.input):
            raise ValueError("Input is not the table published by the pipeline manifest")
    df = load(args.input)
    sets = feature_sets(args.include_retrospective_inbound, args.include_leaky)
    test_months = sorted(m for m in df["ym"].unique() if m >= args.test_from)[: args.folds]
    if pipeline_manifest.exists():
        declared = [f"{y:04d}-{m:02d}" for y, m in upstream["config"]["months"]]
        expected = [m for m in declared if m >= args.test_from][:args.folds]
        if test_months != expected:
            raise ValueError(f"Test-month coverage mismatch: expected {expected}, found {test_months}")
    if not test_months:
        raise ValueError("No test months at or after --test-from")
    print(f"{len(df):,} departures; {len(test_months)} test months: {test_months[0]} .. {test_months[-1]}")

    preds = Parallel(n_jobs=args.jobs)(delayed(run_fold)(df, m, sets, args.max_iter) for m in test_months)
    pred = pd.concat(preds, ignore_index=True)
    pred.to_parquet(results / "predictions.parquet")
    models = ["baseline"] + [c for c in pred.columns if "__" in c]

    # Fold variation is reported alongside the pooled, day-resampled intervals.
    rows = []
    for ym, g in pred.groupby("ym"):
        for m in models:
            for subset, gg in [("all", g), ("before_9am", g[g.morning]), ("after_9am", g[~g.morning])]:
                rows.append({"test_month": ym, "model": m, "subset": subset, **metrics(gg["y"], gg[m])})
    folds = pd.DataFrame(rows)
    folds.to_csv(results / "metrics_folds.csv", index=False)

    # Pooled over every test month, plus fold mean/sd and day-bootstrap gap to baseline.
    summ = []
    for m in models:
        f = folds[(folds.model == m) & (folds.subset == "all")]
        r = {"model": m, **metrics(pred["y"], pred[m]),
             "roc_auc_fold_mean": f.roc_auc.mean(), "roc_auc_fold_sd": f.roc_auc.std(),
             "brier_fold_mean": f.brier.mean(), "brier_fold_sd": f.brier.std()}
        for subset, g in [("before_9am", pred[pred.morning]), ("after_9am", pred[~pred.morning])]:
            mm = metrics(g["y"], g[m])
            r[f"roc_auc_{subset}"], r[f"brier_{subset}"] = mm["roc_auc"], mm["brier"]
        if m != "baseline":
            r.update(day_bootstrap(pred, m, args.n_boot))
        summ.append(r)
    summ = pd.DataFrame(summ)
    summ.to_csv(results / "metrics_summary.csv", index=False)

    with pd.option_context("display.width", 200, "display.max_columns", 20, "display.float_format", "{:.4f}".format):
        print(summ[["model", "n", "pos_rate", "roc_auc", "pr_auc", "brier", "roc_auc_fold_sd",
                    "roc_auc_before_9am", "roc_auc_after_9am", "d_auc_lo", "d_auc_hi"]].to_string(index=False))

    # Predeclared last non-leaky HGB tier: do not select a winner on test AUC.
    eligible = [m for m in models if m.startswith("hgb") and "LEAKY" not in m]
    chosen = eligible[-1]
    fig, ax = plt.subplots(figsize=(4.5, 4.5))
    for m in ["baseline", chosen]:
        fy, fp = calibration_curve(pred["y"], pred[m], n_bins=10, strategy="quantile")
        ax.plot(fp, fy, "o-", label=m)
    ax.plot([0, 1], [0, 1], "k:", lw=1)
    ax.set(xlabel="predicted P(delay >= 15 min)", ylabel="observed fraction delayed",
           title="Reliability, pooled test months")
    ax.legend()
    fig.tight_layout()
    fig.savefig(results / "reliability.png", dpi=150)
    plt.close(fig)
    config = {"seed": SEED, "feature_sets": sets, "test_months": test_months,
              "folds": [{"test_month": m, "train_months": sorted(df.loc[df.ym < m, "ym"].unique()),
                         "n_train": int((df.ym < m).sum()), "n_test": int((df.ym == m).sum())} for m in test_months],
              "hgb_params": make_hgb(args.max_iter).get_params(),
              "lr_params": {"C": 1., "max_iter": 3000, "impute": "train median + indicators",
                            "scale": "train StandardScaler", "one_hot_min_frequency": 20},
              "n_boot": args.n_boot, "jobs": args.jobs,
              "retrospective_inbound": args.include_retrospective_inbound,
              "include_leaky": args.include_leaky, "reliability_model_predeclared": chosen}
    input_paths = [args.input]
    if pipeline_manifest.exists():
        input_paths.append(pipeline_manifest)
    artifacts = [results / name for name in ["predictions.parquet", "metrics_folds.csv", "metrics_summary.csv", "reliability.png"]]
    write_manifest(results / "evaluation_manifest.json", input_paths, config, artifacts)
    mlflow.set_tracking_uri(f"sqlite:///{(results / 'mlflow.db').resolve()}")
    experiment_name = "pit-delay-rolling-origin-integrated"
    if mlflow.get_experiment_by_name(experiment_name) is None:
        mlflow.create_experiment(experiment_name, artifact_location=(results / "mlartifacts").resolve().as_uri())
    mlflow.set_experiment(experiment_name)
    for row in summ.to_dict("records"):
        name = row["model"]
        with mlflow.start_run(run_name=name):
            mlflow.log_params({"model": name, "seed": SEED, "max_iter": args.max_iter,
                               "test_months": ",".join(test_months),
                               "retrospective_inbound": args.include_retrospective_inbound,
                               "include_leaky": args.include_leaky})
            mlflow.log_metrics({k: float(v) for k, v in row.items() if k != "model" and pd.notna(v)})
            # Exact data/code hashes, fold configuration, predictions and plots.
            for path in artifacts + [results / "evaluation_manifest.json"] + input_paths[1:]:
                mlflow.log_artifact(str(path))
    print(f"\nWrote metrics, predictions, reliability diagram, provenance and MLflow records to {results}")


if __name__ == "__main__":
    main()
