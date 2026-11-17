"""Add a small neural network (MLP) next to logistic regression and boosted trees.

  uv run python scripts/08_mlp.py

Binary task (delay >= 15 min), all four honest tiers. Added after the main
models were frozen, as a second nonlinear model family:

1. Selection on the 2024 months only, as in 04_select.py: a small grid of
   hidden layers and L2 penalty, chosen by mean monthly log loss.
2. The chosen setting is scored once on the test months, with three random
   seeds, because a network's result depends on its initialisation.
3. Comparison with the saved logistic-regression and boosted-tree predictions
   from 05_evaluate.py: pooled metrics, a day-level bootstrap for the
   differences, fit time, and partial dependence on the inbound delay.

Writes results/mlp/*.csv, predictions.parquet and results/figures/mlp_*.png.
"""

import argparse
import itertools
import json
import sys
import time
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dataset import tier_columns
from src.ml_model.cohort import require_months, assert_same, write as write_cohort
from src.ml_model.parallel import run_parallel
from src.ml_model.folds import load_table, monthly_folds
from src.ml_model.metrics import day_bootstrap, scores
from src.ml_model.models import make_hgb, make_lr, make_mlp
from src.ml_model.tasks import make_labels
from src.utils.constants import TARGET
from src.utils.cli import run

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
OUT = RES / "mlp"
FIG = RES / "figures"
GRID = [dict(hidden=list(h), alpha=a) for h, a in itertools.product(((64,), (128, 64)), (1e-4, 1e-3))]
SEEDS = (0, 1, 2)
BLUE, LIGHT, ORANGE, INK = "#2F5FA8", "#6E9BD8", "#B4521A", "#14213D"


def fit_month(df, fold, y, columns, params, seed):
    tr, te = fold.train_index, fold.test_index
    start = time.perf_counter()
    model = make_mlp(columns, hidden=tuple(params["hidden"]), alpha=params["alpha"], seed=seed)
    probs = model.fit(df.loc[tr, columns], y[tr]).predict_proba(df.loc[te, columns])
    return {"test_month": str(fold.test_month), "params": json.dumps(params, sort_keys=True),
            "seed": seed, "seconds": time.perf_counter() - start,
            "epochs": int(model[-1].n_iter_)}, te, probs


def partial_dependence(df, y, columns, selection, mlp_params):
    """Average P(late) as the inbound delay is set to each grid value (fit on 2023-24)."""
    train = df[df["month_start"] < pd.Timestamp("2025-01-01")]
    yt = y[train.index]
    models = {"Logistic regression": make_lr(columns, **selection["lr"]),
              "Boosted trees": make_hgb(**selection["hgb"]),
              "MLP": make_mlp(columns, hidden=tuple(mlp_params["hidden"]), alpha=mlp_params["alpha"])}
    for m in models.values():
        m.fit(train[columns], yt)
    sample = train[train["has_inbound"] == 1].sample(4000, random_state=0)
    grid = np.arange(-20, 181, 5)
    curves = {}
    for name, m in models.items():
        vals = []
        for v in grid:
            X = sample[columns].copy()
            X["in_known_delay_min"] = float(v)
            vals.append(m.predict_proba(X)[:, 1].mean())
        curves[name] = vals
    return pd.DataFrame({"inbound_delay_min": grid, **curves})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", default="2025-01")
    ap.add_argument("--last", default="2026-08")
    ap.add_argument("--jobs", type=int, default=None)
    ap.add_argument("--threads-per-job", type=int, default=None)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    warnings.simplefilter("ignore")
    df = load_table()
    require_months(df, args.first, args.last)
    test_folds = monthly_folds(df, args.first, args.last)
    expected = df.loc[np.concatenate([f.test_index for f in test_folds])]
    saved = pd.read_parquet(RES / "binary" / "predictions.parquet")
    assert_same(expected, saved, "MLP reference predictions")
    y = make_labels(df[TARGET].to_numpy(), "binary")
    columns = list(tier_columns(4))
    selection = json.loads((RES / "selection.json").read_text())["binary"]

    # 1. Selection on 2024.
    sel_folds = monthly_folds(df, "2024-01", "2024-12")
    runs = run_parallel(fit_month, [(df, f, y, columns, p, 0) for p in GRID for f in sel_folds],
                        n_jobs=args.jobs, threads_per_job=args.threads_per_job)
    rows = [{**info, **{k: v for k, v in scores(y[te], probs).items() if k in ("log_loss", "brier", "roc_auc")}}
            for info, te, probs in runs]
    sel = pd.DataFrame(rows)
    sel.to_csv(OUT / "selection_folds.csv", index=False)
    sel_sum = (sel.groupby("params").agg(log_loss=("log_loss", "mean"), log_loss_sd=("log_loss", "std"),
                                         roc_auc=("roc_auc", "mean"), seconds=("seconds", "mean"),
                                         epochs=("epochs", "mean"))
               .reset_index().sort_values("log_loss"))
    sel_sum.to_csv(OUT / "selection.csv", index=False)
    chosen = json.loads(sel_sum.iloc[0]["params"])
    (OUT / "selection.json").write_text(json.dumps(chosen, indent=2))
    print(sel_sum.to_string(index=False)); print("chosen", chosen)

    # 2. Test months, once, three seeds.
    runs = run_parallel(fit_month, [(df, f, y, columns, chosen, s) for s in SEEDS for f in test_folds],
                        n_jobs=args.jobs, threads_per_job=args.threads_per_job)
    # The saved predictions must come from this same table (same rows, same labels).
    assert (y[saved.index] == saved["y"].to_numpy()).all()
    assert (df.loc[saved.index, "FlightDate"].astype(str).to_numpy() == saved["FlightDate"].astype(str).to_numpy()).all()
    pred = saved[["flight_id", "dep_delay_minutes", "FlightDate", "month_start", "sched_hour_local", "y"]].copy()
    for s in SEEDS:
        col = np.full(len(df), np.nan)
        for info, te, probs in runs:
            if info["seed"] == s:
                col[te] = probs[:, 1]
        pred[f"mlp_seed{s}__p1"] = col[pred.index]
    pred["mlp__p1"] = pred[[f"mlp_seed{s}__p1" for s in SEEDS]].mean(axis=1)
    for m in ("baseline", "lr__t4_weather", "hgb__t4_weather"):
        pred[f"{m}__p1"] = saved[f"{m}__p1"]
    pred.to_parquet(OUT / "predictions.parquet")
    write_cohort(OUT / "cohort.json", pred)
    timing = pd.DataFrame([info for info, _, _ in runs])
    timing.to_csv(OUT / "test_fit_times.csv", index=False)

    yv = pred["y"].to_numpy()
    days = pred["FlightDate"].astype(str).to_numpy()
    morning = pred["sched_hour_local"].astype(int).to_numpy() < 9
    two = lambda p: np.column_stack([1 - p, p])
    names = {"baseline": "Hour x carrier baseline", "lr__t4_weather": "Logistic regression (linear)",
             "hgb__t4_weather": "Boosted trees (nonlinear)", "mlp_seed0": "MLP, seed 0",
             "mlp_seed1": "MLP, seed 1", "mlp_seed2": "MLP, seed 2", "mlp": "MLP (nonlinear), 3-seed average"}
    summary = []
    for m, label in names.items():
        p = two(pred[f"{m}__p1"].to_numpy())
        s = scores(yv, p)
        row = {"model": label, "roc_auc": s["roc_auc"], "pr_auc": s["pr_auc"], "brier": s["brier"],
               "log_loss": s["log_loss"],
               "roc_auc_before_9am": scores(yv[morning], p[morning])["roc_auc"],
               "roc_auc_after_9am": scores(yv[~morning], p[~morning])["roc_auc"]}
        if m in ("mlp", "lr__t4_weather"):
            for ref in ("hgb__t4_weather",):
                lo, hi = day_bootstrap(days, yv, p, two(pred[f"{ref}__p1"].to_numpy()), "roc_auc", 200)
                row["d_auc_vs_trees_lo"], row["d_auc_vs_trees_hi"] = lo, hi
        if m == "mlp":
            lo, hi = day_bootstrap(days, yv, p, two(pred["lr__t4_weather__p1"].to_numpy()), "roc_auc", 200)
            row["d_auc_vs_lr_lo"], row["d_auc_vs_lr_hi"] = lo, hi
        summary.append(row)
    summary = pd.DataFrame(summary)
    monthly = []
    for mo in np.unique(pred["month_start"]):
        sel_m = (pred["month_start"] == mo).to_numpy()
        for m in ("lr__t4_weather", "hgb__t4_weather", "mlp"):
            monthly.append({"test_month": str(pd.Timestamp(mo).date()), "model": m,
                            "roc_auc": scores(yv[sel_m], two(pred.loc[sel_m, f"{m}__p1"].to_numpy()))["roc_auc"]})
    monthly = pd.DataFrame(monthly)
    monthly.to_csv(OUT / "fold_metrics.csv", index=False)
    piv = monthly.pivot(index="test_month", columns="model", values="roc_auc")
    seed_auc = summary[summary.model.str.startswith("MLP, seed")]["roc_auc"]
    extra = {"mlp_seed_auc_range": float(seed_auc.max() - seed_auc.min()),
             "months_mlp_beats_lr": int((piv["mlp"] > piv["lr__t4_weather"]).sum()),
             "months_trees_beat_mlp": int((piv["hgb__t4_weather"] > piv["mlp"]).sum()),
             "months": int(len(piv)),
             "mlp_fit_seconds_mean": float(timing["seconds"].mean()),
             "mlp_epochs_mean": float(timing["epochs"].mean())}
    summary.to_csv(OUT / "summary.csv", index=False)
    (OUT / "extra.json").write_text(json.dumps(extra, indent=2))

    # 3. Partial dependence and figures.
    pdp = partial_dependence(df, y, columns, selection, chosen)
    pdp.to_csv(OUT / "partial_dependence.csv", index=False)
    plt.rcParams.update({"font.size": 17})
    fig, ax = plt.subplots(figsize=(8.4, 5.4))
    for name, color, ls in (("Boosted trees", BLUE, "-"), ("MLP", ORANGE, "-"), ("Logistic regression", LIGHT, "--")):
        ax.plot(pdp["inbound_delay_min"], pdp[name] * 100, color=color, lw=4, ls=ls, label=name)
    ax.set(xlabel="Inbound aircraft's delay so far (min)", ylabel="Average predicted P(late), %", xlim=(-20, 180), ylim=(0, 70))
    ax.legend(frameon=False, loc="lower right"); ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#E3E6EB")
    fig.tight_layout(); fig.savefig(FIG / "mlp_partial_dependence.png", dpi=200); plt.close(fig)

    with pd.option_context("display.width", 250, "display.max_columns", 20, "display.float_format", "{:.4f}".format):
        print(summary.to_string(index=False))
    print(json.dumps(extra, indent=2))
    print(pdp.iloc[::4].round(3).to_string(index=False))


if __name__ == "__main__":
    run(main)
