"""Where the frozen model's skill comes from, and where it fails.

  uv run python scripts/07_analysis.py

Run after 05_evaluate.py (both tasks). Two analyses on the test months only;
nothing here changes a model or a setting.

1. Permutation importance of the binary boosted-tree model with all four tiers.
   Each test month is predicted by a model trained exactly as in 05_evaluate.py.
   Then the columns of one tier (or one feature) are shuffled together across
   that month's flights and the pooled ROC-AUC and log loss are recomputed.
   Shuffling a whole tier at once keeps the columns of the tier consistent with
   each other, so correlated features inside a tier do not hide each other.
   The drop measures what the model loses when that information is cut while
   everything else is kept. This differs from the cumulative tier table, which
   measures what each tier adds on top of the earlier ones.

2. Errors by group: ROC-AUC, Brier and calibration-in-the-large of the saved
   test predictions within groups of flights (inbound status, departure time,
   carrier, first flight of the day, weather), with a day-level bootstrap
   interval for the gain over the hour x carrier baseline.

Writes results/analysis/*.csv and results/figures/analysis_*.png.
"""

import argparse
import sys
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import log_loss, roc_auc_score

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dataset import tier_columns
from src.ml_model.folds import load_table, monthly_folds
from src.ml_model.metrics import day_bootstrap, scores
from src.ml_model.models import make_hgb
from src.ml_model.parallel import run_parallel
from src.ml_model.tasks import load_selection, make_labels
from src.utils.cli import require, run
from src.utils.constants import FEATURE_TIERS, TARGET

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
OUT = RES / "analysis"
FIG = RES / "figures"
TIER_LABELS = {"t1_schedule": "Schedule", "t2_airport_today": "PIT today",
               "t3_inbound": "Inbound aircraft", "t4_weather": "Weather"}
BLUE, GREY, LIGHT = "#2F5FA8", "#8C96A3", "#6E9BD8"
N_REPEATS = 5


def _shuffled(X: pd.DataFrame, cols: list[str], perm: np.ndarray) -> pd.DataFrame:
    X = X.copy()
    for c in cols:  # same permutation for every column of the group
        X[c] = X[c].take(perm).set_axis(X.index)
    return X


def permute_fold(df, fold, y, params, columns, groups, seed):
    tr, te = fold.train_index, fold.test_index
    model = make_hgb(**params).fit(df.loc[tr, columns], y[tr])
    X_te = df.loc[te, columns]
    base = model.predict_proba(X_te)[:, 1]
    rng = np.random.default_rng([seed, fold.test_month.year, fold.test_month.month])
    shuffled = {}
    for name, cols in groups.items():
        shuffled[name] = [model.predict_proba(_shuffled(X_te, cols, rng.permutation(len(te))))[:, 1]
                          for _ in range(N_REPEATS)]
    return te, base, shuffled


def permutation_importance(df, folds, selection, n_jobs, threads_per_job):
    y = make_labels(df[TARGET].to_numpy(), "binary")
    columns = list(tier_columns(4))
    groups = {f"tier:{t}": list(cols) for t, cols in FEATURE_TIERS.items()}
    groups.update({f"feature:{c}": [c] for c in columns})
    parts = run_parallel(permute_fold, [(df, f, y, selection, columns, groups, 0) for f in folds],
                         n_jobs=n_jobs, threads_per_job=threads_per_job,
                         cost=lambda job: len(job[1].train_index))

    idx = np.concatenate([te for te, _, _ in parts])
    y_te = y[idx]
    base = np.concatenate([b for _, b, _ in parts])
    auc0, ll0 = roc_auc_score(y_te, base), log_loss(y_te, base)
    rows = []
    for name in groups:
        aucs, lls = [], []
        for r in range(N_REPEATS):
            p = np.concatenate([s[name][r] for _, _, s in parts])
            aucs.append(auc0 - roc_auc_score(y_te, p))
            lls.append(log_loss(y_te, p) - ll0)
        # How many test months lose AUC when this group is shuffled (first repeat).
        months_hurt = sum(
            roc_auc_score(y[te], b) > roc_auc_score(y[te], s[name][0]) for te, b, s in parts)
        kind, label = name.split(":", 1)
        tier = label if kind == "tier" else next(t for t, c in FEATURE_TIERS.items() if label in c)
        rows.append({"kind": kind, "name": label, "tier": tier,
                     "auc_drop": np.mean(aucs), "auc_drop_sd": np.std(aucs, ddof=1),
                     "log_loss_rise": np.mean(lls), "log_loss_rise_sd": np.std(lls, ddof=1),
                     "months_hurt": months_hurt, "months": len(parts)})
    res = pd.DataFrame(rows).sort_values(["kind", "auc_drop"], ascending=[False, False])
    return res, auc0, ll0


def group_table(pred: pd.DataFrame, df: pd.DataFrame) -> pd.DataFrame:
    """Scores of the saved binary predictions inside groups of test flights."""
    meta = df.loc[pred.index]
    if not (meta["FlightDate"].astype(str).to_numpy() == pred["FlightDate"].astype(str).to_numpy()).all():
        raise ValueError("saved predictions do not line up with the feature table; rerun 05_evaluate.py")
    hour = meta["sched_hour_local"].astype(int)
    bad_wx = (meta[["wx_rain", "wx_snow", "wx_thunder", "wx_fog_mist"]].fillna(0).sum(axis=1) > 0)
    carriers = meta["Reporting_Airline"].astype(str)
    top = carriers.value_counts().index[:6]
    groupings = {
        "inbound status at cutoff": meta["in_status"].astype(str),
        "scheduled departure (local)": pd.cut(hour, [-1, 8, 11, 16, 23],
                                              labels=["before 09", "09-11", "12-16", "17 and later"]).astype(str),
        "first flight of the day": meta["first_flight_of_day"].map({1.0: "yes", 0.0: "no"}).astype(str),
        "weather at cutoff": np.where(bad_wx, "rain, snow, storm or fog", "none of those"),
        "carrier": carriers.where(carriers.isin(top), "other"),
    }
    y = pred["y"].to_numpy()
    days = pred["FlightDate"].astype(str).to_numpy()
    probs = {m: np.column_stack([1 - pred[f"{m}__p1"], pred[f"{m}__p1"]])
             for m in ("baseline", "hgb__t1_schedule", "hgb__t2_airport_today",
                       "hgb__t3_inbound", "hgb__t4_weather")}
    rows = []
    for gname, labels in groupings.items():
        labels = np.asarray(labels)
        for level in pd.Series(labels).value_counts().index:
            sel = labels == level
            row = {"grouping": gname, "group": level, "n": int(sel.sum()),
                   "share_of_flights": sel.mean(), "late_rate": y[sel].mean(),
                   "mean_predicted": probs["hgb__t4_weather"][sel, 1].mean()}
            for m, p in probs.items():
                s = scores(y[sel], p[sel])
                row[f"auc_{m}"] = s["roc_auc"]
                row[f"brier_{m}"] = s["brier"]
            row["brier_skill_vs_baseline"] = 1 - row["brier_hgb__t4_weather"] / row["brier_baseline"]
            if sel.sum() >= 300 and 0 < y[sel].mean() < 1:
                lo, hi = day_bootstrap(days[sel], y[sel], probs["hgb__t4_weather"][sel],
                                       probs["baseline"][sel], "roc_auc", n_boot=200)
                row["d_auc_lo"], row["d_auc_hi"] = lo, hi
            rows.append(row)
    return pd.DataFrame(rows)


def multiclass_groups(pred: pd.DataFrame, df: pd.DataFrame) -> pd.DataFrame:
    """ROC-AUC for the 60+ class by inbound status and departure time."""
    meta = df.loc[pred.index]
    hour = meta["sched_hour_local"].astype(int)
    groupings = {"inbound status at cutoff": meta["in_status"].astype(str),
                 "scheduled departure (local)": np.where(hour < 9, "before 09", "09 and later")}
    y = pred["y"].to_numpy()
    rows = []
    for gname, labels in groupings.items():
        labels = np.asarray(labels)
        for level in pd.Series(labels).value_counts().index:
            sel = labels == level
            is60 = (y[sel] == 2).astype(int)
            row = {"grouping": gname, "group": level, "n": int(sel.sum()), "share_60plus": is60.mean()}
            for m in ("baseline", "hgb__t4_weather"):
                p = pred.loc[sel, f"{m}__p2"].to_numpy()
                row[f"auc60_{m}"] = roc_auc_score(is60, p) if 0 < is60.mean() < 1 else np.nan
                row[f"mean_p60_{m}"] = p.mean()
            rows.append(row)
    return pd.DataFrame(rows)


def figures(imp: pd.DataFrame, groups: pd.DataFrame) -> None:
    t = imp[imp.kind == "tier"].set_index("name").loc[list(FEATURE_TIERS)]
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    ax.barh([TIER_LABELS[n] for n in t.index][::-1], t.auc_drop[::-1], xerr=t.auc_drop_sd[::-1],
            color=BLUE)
    for i, v in enumerate(t.auc_drop[::-1]):
        ax.text(v, i, f"  {v:.3f}", va="center", fontsize=9)
    ax.set_xlabel("ROC-AUC lost when the tier is shuffled")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "analysis_tier_importance.png", dpi=200); plt.close(fig)

    f = imp[imp.kind == "feature"].head(12)
    fig, ax = plt.subplots(figsize=(6.8, 4.4))
    colors = {"t1_schedule": GREY, "t2_airport_today": LIGHT, "t3_inbound": BLUE, "t4_weather": "#C8641A"}
    ax.barh(f.name[::-1], f.auc_drop[::-1], color=[colors[x] for x in f.tier[::-1]])
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in colors.values()]
    ax.legend(handles, [TIER_LABELS[k] for k in colors], frameon=False, fontsize=8, loc="lower right")
    ax.set_xlabel("ROC-AUC lost when the feature is shuffled")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "analysis_feature_importance.png", dpi=200); plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, gname in zip(axes, ("inbound status at cutoff", "scheduled departure (local)")):
        g = groups[groups.grouping == gname]
        if gname.startswith("scheduled"):
            g = g.set_index("group").loc[["before 09", "09-11", "12-16", "17 and later"]].reset_index()
        x = np.arange(len(g))
        ax.bar(x - 0.2, g.auc_baseline, 0.4, color=GREY, label="Baseline")
        ax.bar(x + 0.2, g["auc_hgb__t4_weather"], 0.4, color=BLUE, label="Boosted trees, t1-t4")
        ax.set_xticks(x, [f"{a}\n(n={n:,})" for a, n in zip(g.group, g.n)], fontsize=8)
        ax.set_ylim(0.45, 0.95); ax.set_title(gname, fontsize=10)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("ROC-AUC, P(delay >= 15 min)"); axes[0].legend(frameon=False, fontsize=8)
    fig.tight_layout(); fig.savefig(FIG / "analysis_groups.png", dpi=200); plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=None,
                    help="parallel workers (default: sized to this machine and the number of folds)")
    ap.add_argument("--threads-per-job", type=int, default=None,
                    help="threads per worker (default: usable cores // workers)")
    args = ap.parse_args()
    warnings.simplefilter("ignore")
    # Check every input before writing anything.
    selection = load_selection("binary")["hgb"]
    binary_path = require(RES / "binary" / "predictions.parquet",
                          "run scripts/05_evaluate.py --task binary")
    mc_path = require(RES / "multiclass" / "predictions.parquet",
                      "run scripts/04_select.py --task multiclass, then 05_evaluate.py --task multiclass")
    OUT.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    df = load_table()
    folds = monthly_folds(df, "2025-01", "2026-12")

    pred = pd.read_parquet(binary_path)
    groups = group_table(pred, df)
    groups.to_csv(OUT / "group_errors.csv", index=False)
    mc = multiclass_groups(pd.read_parquet(mc_path), df)
    mc.to_csv(OUT / "group_errors_multiclass.csv", index=False)

    imp, auc0, ll0 = permutation_importance(df, folds, selection, args.jobs, args.threads_per_job)
    imp.to_csv(OUT / "permutation_importance.csv", index=False)
    saved = roc_auc_score(pred["y"], pred["hgb__t4_weather__p1"])
    print(f"refit check: AUC {auc0:.4f} (saved predictions {saved:.4f}), log loss {ll0:.4f}")
    figures(imp, groups)

    with pd.option_context("display.width", 250, "display.max_columns", 30,
                           "display.float_format", "{:.4f}".format):
        print(imp.drop(columns="tier").head(20).to_string(index=False))
        print(groups[["grouping", "group", "n", "late_rate", "mean_predicted", "auc_baseline",
                      "auc_hgb__t3_inbound", "auc_hgb__t4_weather", "brier_skill_vs_baseline",
                      "d_auc_lo", "d_auc_hi"]].to_string(index=False))
        print(mc.to_string(index=False))
    print(f"\nwrote {OUT}/permutation_importance.csv, group_errors.csv, group_errors_multiclass.csv")


if __name__ == "__main__":
    run(main)
