"""Rolling-origin evaluation: baseline vs. logistic regression vs. gradient-boosted trees.

  uv run python src/pit_model/evaluate.py                 # all 24 test months (2024-01 .. 2025-12)
  uv run python src/pit_model/evaluate.py --folds 3       # quick run on the first 3 test months

Fold k trains on every month before test month k (expanding window, never shuffled).
Writes results/metrics_folds.csv, results/metrics_summary.csv, results/predictions.parquet,
results/reliability.png, and one MLflow run per (model, feature set) to mlflow.db.
"""

import argparse
import warnings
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

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
SEED = 0

CAT = ["Reporting_Airline", "Dest", "sched_hour", "weekday", "month", "in_status"]
TIERS = {
    "t1_schedule": ["sched_hour", "Reporting_Airline", "weekday", "month", "Dest",
                    "first_flight_of_day", "Distance"],
    "t2_pit_today": ["pit_n_sched_before", "pit_n_departed", "pit_mean_delay_departed",
                     "pit_frac_late_departed", "pit_n_waiting"],
    "t3_inbound": ["in_status", "in_known_delay", "in_sched_turn_min", "no_inbound_leg"],
    "t4_weather": ["wx_tmpf", "wx_dwpf", "wx_sknt", "wx_gust_filled", "wx_vsby", "wx_ceiling_ft_filled", "wx_p01i",
                   "wx_snow", "wx_thunder", "wx_rain", "wx_fog_mist", "wx_ceiling_layer"],
    "t4_LEAKY": ["leak_day_frac_late", "leak_in_arr_delay", "leak_pit_n_cancelled", "leak_in_cancelled"],
}


def feature_sets() -> dict[str, list[str]]:
    out, acc = {}, []
    for name, cols in TIERS.items():
        acc = acc + cols
        out[name] = list(acc)
    return out


def load() -> pd.DataFrame:
    df = pl.read_parquet(ROOT / "data" / "clean" / "pit_departures.parquet").to_pandas()
    for c in CAT:
        df[c] = df[c].astype(str).astype("category")  # category list only, no outcomes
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
        ("num", make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler()), num),
    ])
    return make_pipeline(pre, LogisticRegression(max_iter=3000, C=1.0))


def make_hgb():
    return HistGradientBoostingClassifier(
        learning_rate=0.05, max_iter=300, max_leaf_nodes=31, min_samples_leaf=50,
        l2_regularization=1.0, categorical_features="from_dtype", early_stopping=False,
        random_state=SEED,
    )


def run_fold(df: pd.DataFrame, test_ym: str, sets: dict) -> pd.DataFrame:
    train, test = df[df["ym"] < test_ym], df[df["ym"] == test_ym]
    out = test[["FlightDate", "ym", "sched_hour", "morning", "y"]].copy()
    out["baseline"] = baseline(train, test)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for name, cols in sets.items():
            out[f"lr__{name}"] = make_lr(cols).fit(train[cols], train["y"]).predict_proba(test[cols])[:, 1]
            out[f"hgb__{name}"] = make_hgb().fit(train[cols], train["y"]).predict_proba(test[cols])[:, 1]
    return out


# ---------------------------------------------------------------- metrics
def metrics(y, p) -> dict:
    return {"n": len(y), "pos_rate": float(np.mean(y)), "roc_auc": roc_auc_score(y, p),
            "pr_auc": average_precision_score(y, p), "brier": brier_score_loss(y, p)}


def day_bootstrap(pred: pd.DataFrame, col: str, n_boot: int = 300) -> dict:
    """95% interval of (model - baseline) for ROC-AUC and Brier, resampling whole days."""
    days = pred["FlightDate"].unique()
    idx = {d: np.flatnonzero(pred["FlightDate"].to_numpy() == d) for d in days}
    y, pb, pm = pred["y"].to_numpy(), pred["baseline"].to_numpy(), pred[col].to_numpy()
    rng = np.random.default_rng(SEED)
    d_auc, d_brier = [], []
    for _ in range(n_boot):
        rows = np.concatenate([idx[d] for d in rng.choice(days, len(days))])
        d_auc.append(roc_auc_score(y[rows], pm[rows]) - roc_auc_score(y[rows], pb[rows]))
        d_brier.append(np.mean((pm[rows] - y[rows]) ** 2) - np.mean((pb[rows] - y[rows]) ** 2))
    q = lambda a: np.percentile(a, [2.5, 97.5])
    (a_lo, a_hi), (b_lo, b_hi) = q(d_auc), q(d_brier)
    return {"d_auc_lo": a_lo, "d_auc_hi": a_hi, "d_brier_lo": b_lo, "d_brier_hi": b_hi}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, default=None, help="only the first N test months")
    ap.add_argument("--n-boot", type=int, default=300)
    ap.add_argument("--test-from", default="2024-01", help="first test month (YYYY-MM)")
    args = ap.parse_args()

    df = load()
    sets = feature_sets()
    test_months = sorted(m for m in df["ym"].unique() if m >= args.test_from)[: args.folds]
    print(f"{len(df):,} departures; {len(test_months)} test months: {test_months[0]} .. {test_months[-1]}")

    preds = Parallel(n_jobs=-1)(delayed(run_fold)(df, m, sets) for m in test_months)
    pred = pd.concat(preds, ignore_index=True)
    pred.to_parquet(RESULTS / "predictions.parquet")
    models = ["baseline"] + [c for c in pred.columns if "__" in c]

    # Per-fold metrics (the spread across months is the honest error bar).
    rows = []
    for ym, g in pred.groupby("ym"):
        for m in models:
            for subset, gg in [("all", g), ("before_9am", g[g.morning]), ("after_9am", g[~g.morning])]:
                rows.append({"test_month": ym, "model": m, "subset": subset, **metrics(gg["y"], gg[m])})
    folds = pd.DataFrame(rows)
    folds.to_csv(RESULTS / "metrics_folds.csv", index=False)

    # Pooled over every test month, plus fold mean/sd and day-bootstrap gap to baseline.
    summ = []
    mlflow.set_tracking_uri(f"sqlite:///{ROOT / 'mlflow.db'}")
    mlflow.set_experiment("pit-delay-rolling-origin")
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
        with mlflow.start_run(run_name=m):
            mlflow.log_params({"model": m.split("__")[0], "features": m.split("__")[-1],
                               "test_months": f"{test_months[0]}..{test_months[-1]}"})
            mlflow.log_metrics({k: float(v) for k, v in r.items() if k != "model" and pd.notna(v)})
    summ = pd.DataFrame(summ)
    summ.to_csv(RESULTS / "metrics_summary.csv", index=False)

    with pd.option_context("display.width", 200, "display.max_columns", 20, "display.float_format", "{:.4f}".format):
        print(summ[["model", "n", "pos_rate", "roc_auc", "pr_auc", "brier", "roc_auc_fold_sd",
                    "roc_auc_before_9am", "roc_auc_after_9am", "d_auc_lo", "d_auc_hi"]].to_string(index=False))

    # Reliability diagram: baseline vs. best honest HGB.
    honest = [m for m in models if m.startswith("hgb") and "LEAKY" not in m]
    best = max(honest, key=lambda m: roc_auc_score(pred["y"], pred[m]))
    fig, ax = plt.subplots(figsize=(4.5, 4.5))
    for m in ["baseline", best]:
        fy, fp = calibration_curve(pred["y"], pred[m], n_bins=10, strategy="quantile")
        ax.plot(fp, fy, "o-", label=m)
    ax.plot([0, 1], [0, 1], "k:", lw=1)
    ax.set(xlabel="predicted P(delay >= 15 min)", ylabel="observed fraction delayed",
           title="Reliability, pooled test months")
    ax.legend()
    fig.tight_layout()
    fig.savefig(RESULTS / "reliability.png", dpi=150)
    print(f"\nwrote results/metrics_folds.csv, metrics_summary.csv, predictions.parquet, reliability.png")


if __name__ == "__main__":
    main()
