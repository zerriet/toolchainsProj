"""Choose model settings on the 2024 selection months only (Lecture 9).

  uv run python scripts/04_select.py

For each task (binary >= 15 min, three delay classes) and each candidate
setting, fit on every month before each 2024 month and score that month, with
all four honest tiers. The criterion is the mean monthly log loss, a proper
scoring rule that rewards correct probabilities. The test months (2025 on) are
never touched here. Writes results/selection.csv and results/selection.json,
which scripts/05_evaluate.py reads.
"""

import argparse
import itertools
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from threadpoolctl import threadpool_limits

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dataset import tier_columns
from src.ml_model.folds import load_table, monthly_folds
from src.ml_model.metrics import scores
from src.ml_model.models import make_hgb, make_lr
from src.ml_model.tasks import TASKS, make_labels
from src.utils.constants import TARGET

RESULTS = Path(__file__).resolve().parents[1] / "results"

# Round 1 (lr 0.05/0.1 x leaves 15/31/63 x min leaf 50/200, 300 trees) picked
# the smallest trees and the lowest rate, both on the grid's edge. Round 2 widens
# the grid past that edge (rate 0.1 lost every round-1 comparison, so it is
# dropped); it still contains the round-1 winners.
HGB_GRID = [dict(learning_rate=lr, max_leaf_nodes=leaves, min_samples_leaf=leaf,
                 l2_regularization=1.0)
            for lr, leaves, leaf in itertools.product((0.02, 0.05), (7, 15, 31), (50, 200))]
# The number of trees is read off one fit: without early stopping or subsampling,
# the first k stages of a 1000-tree model are exactly a k-tree model.
HGB_STAGES = (100, 200, 300, 500, 800, 1000)
LR_GRID = [dict(C=c) for c in (0.01, 0.1, 1.0)]


def run_one(df, fold, task, kind, params, columns):
    y = make_labels(df[TARGET].to_numpy(), task)
    tr, te = df.loc[fold.train_index, columns], df.loc[fold.test_index, columns]
    y_te = y[fold.test_index]
    if kind == "hgb":
        model = make_hgb(**params, max_iter=max(HGB_STAGES)).fit(tr, y[fold.train_index])
        staged = ((k, p) for k, p in enumerate(model.staged_predict_proba(te), 1) if k in HGB_STAGES)
        candidates = [({**params, "max_iter": k}, p) for k, p in staged]
    else:
        candidates = [(params, make_lr(columns, **params).fit(tr, y[fold.train_index]).predict_proba(te))]
    rows = []
    for setting, probs in candidates:
        s = scores(y_te, probs)
        rows.append({"task": task, "model": kind, "params": json.dumps(setting, sort_keys=True),
                     "test_month": str(fold.test_month), "log_loss": s["log_loss"], "brier": s["brier"]})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", default="2024-01")
    ap.add_argument("--last", default="2024-12")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()

    df = load_table()
    folds = monthly_folds(df, args.first, args.last)
    columns = list(tier_columns(4))
    print(f"{len(df):,} rows; selection months {folds[0].test_month} .. {folds[-1].test_month}")

    jobs = [(task, kind, params, fold)
            for task in TASKS
            for kind, grid in (("hgb", HGB_GRID), ("lr", LR_GRID))
            for params in grid for fold in folds]
    # Threads share the table without copying it; the native solvers release the GIL.
    warnings.simplefilter("ignore")
    with threadpool_limits(2):
        rows = Parallel(n_jobs=args.jobs, backend="threading", verbose=5)(
            delayed(run_one)(df, fold, task, kind, params, columns)
            for task, kind, params, fold in jobs)
    res = pd.DataFrame([r for batch in rows for r in batch])
    RESULTS.mkdir(exist_ok=True)
    res.to_csv(RESULTS / "selection_folds.csv", index=False)

    summary = (res.groupby(["task", "model", "params"])
               .agg(log_loss=("log_loss", "mean"), log_loss_sd=("log_loss", "std"),
                    brier=("brier", "mean"))
               .reset_index().sort_values(["task", "model", "log_loss"]))
    summary.to_csv(RESULTS / "selection.csv", index=False)
    chosen = {task: {kind: json.loads(g.iloc[0]["params"])
                     for kind, g in summary[summary.task == task].groupby("model")}
              for task in TASKS}
    (RESULTS / "selection.json").write_text(json.dumps(chosen, indent=2))
    with pd.option_context("display.width", 200, "display.max_colwidth", 120):
        print(summary.to_string(index=False))
    print(json.dumps(chosen, indent=2))


if __name__ == "__main__":
    main()
