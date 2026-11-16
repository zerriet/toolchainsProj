"""Choose model settings on the 2024 selection months only (Lecture 9).

  uv run python scripts/04_select.py                 # both tasks
  uv run python scripts/04_select.py --task binary   # only what 05/09 need for binary

For each task (binary >= 15 min, three delay classes) and each candidate
setting, fit on every month before each 2024 month and score that month, with
all four honest tiers. The criterion is the mean monthly log loss, a proper
scoring rule that rewards correct probabilities. The test months (2025 on) are
never touched here. Writes results/selection.csv and results/selection.json,
which scripts/05_evaluate.py reads.

Every finished fit is appended to results/selection_progress.jsonl, so a run
stopped part-way resumes where it left off (--fresh starts over). Records from
a different feature table are ignored.
"""

import argparse
import itertools
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dataset import tier_columns
from src.ml_model.checkpoint import Checkpoint, file_identity
from src.ml_model.folds import load_table, monthly_folds
from src.ml_model.metrics import scores
from src.ml_model.models import make_hgb, make_lr
from src.ml_model.parallel import run_parallel
from src.ml_model.tasks import TASKS, make_labels, n_classes
from src.utils.cli import run
from src.utils.constants import FEATURES_PATH, TARGET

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


def job_key(task, kind, params, fold) -> str:
    return json.dumps([task, kind, params, str(fold.test_month)], sort_keys=True)


def job_cost(job) -> tuple:
    """Rank by expected fit time: boosted trees first, more classes first, then
    the folds with the most training rows."""
    _, fold, task, kind, *_ = job
    return (kind == "hgb", n_classes(task), len(fold.train_index))


def merge_previous(path: Path, new: pd.DataFrame, tasks) -> pd.DataFrame:
    """Keep the other task's earlier rows when only one task was rerun."""
    if not path.is_file():
        return new
    old = pd.read_csv(path)
    return pd.concat([old[~old["task"].isin(tasks)], new], ignore_index=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=(*TASKS, "all"), default="all")
    ap.add_argument("--first", default="2024-01")
    ap.add_argument("--last", default="2024-12")
    ap.add_argument("--jobs", type=int, default=None,
                    help="parallel workers (default: sized to this machine and the number of fits)")
    ap.add_argument("--threads-per-job", type=int, default=None,
                    help="threads per worker (default: usable cores // workers)")
    ap.add_argument("--results-dir", type=Path, default=RESULTS)
    ap.add_argument("--fresh", action="store_true", help="ignore saved progress and start over")
    args = ap.parse_args()
    tasks = TASKS if args.task == "all" else (args.task,)
    out = args.results_dir

    df = load_table()
    folds = monthly_folds(df, args.first, args.last)
    columns = list(tier_columns(4))
    print(f"{len(df):,} rows; selection months {folds[0].test_month} .. {folds[-1].test_month}")

    progress = out / "selection_progress.jsonl"
    if args.fresh:
        progress.unlink(missing_ok=True)
    checkpoint = Checkpoint(progress, f"{file_identity(FEATURES_PATH)}:{args.first}:{args.last}")
    jobs = [(df, fold, task, kind, params, columns)
            for task in tasks
            for kind, grid in (("hgb", HGB_GRID), ("lr", LR_GRID))
            for params in grid for fold in folds]
    todo = [job for job in jobs if not checkpoint.done(job_key(*job[2:5], job[1]))]
    print(f"{len(jobs)} fits for {', '.join(tasks)}: {len(jobs) - len(todo)} already saved, "
          f"{len(todo)} to run")

    def run_and_save(df, fold, task, kind, params, columns):
        rows = run_one(df, fold, task, kind, params, columns)
        checkpoint.save(job_key(task, kind, params, fold), rows)
        return rows

    # Threads share the table without copying it; the native solvers release the GIL.
    warnings.simplefilter("ignore")
    try:
        run_parallel(run_and_save, todo, n_jobs=args.jobs, threads_per_job=args.threads_per_job,
                     cost=job_cost)
    except KeyboardInterrupt:
        print(f"\n{len(checkpoint)} of {len(jobs)} fits are saved in {progress}; "
              "run the same command again to resume")
        raise
    res = pd.DataFrame([row for job in jobs for row in checkpoint.rows(job_key(*job[2:5], job[1]))])
    out.mkdir(parents=True, exist_ok=True)
    res = merge_previous(out / "selection_folds.csv", res, tasks)
    res.to_csv(out / "selection_folds.csv", index=False)

    summary = (res.groupby(["task", "model", "params"])
               .agg(log_loss=("log_loss", "mean"), log_loss_sd=("log_loss", "std"),
                    brier=("brier", "mean"))
               .reset_index().sort_values(["task", "model", "log_loss"]))
    summary.to_csv(out / "selection.csv", index=False)
    chosen = {task: {kind: json.loads(g.iloc[0]["params"])
                     for kind, g in summary[summary.task == task].groupby("model")}
              for task in summary["task"].unique()}
    (out / "selection.json").write_text(json.dumps(chosen, indent=2))
    with pd.option_context("display.width", 200, "display.max_colwidth", 120):
        print(summary[summary.task.isin(tasks)].to_string(index=False))
    print(json.dumps({task: chosen[task] for task in tasks}, indent=2))


if __name__ == "__main__":
    run(main)
