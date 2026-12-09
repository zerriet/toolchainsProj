"""Score the in-context learning run; write tables, figures and RESULTS.md.

  uv run python scripts/09_llm_results.py                          # results/llm
  uv run python scripts/09_llm_results.py --test                   # results/llm_test
  uv run python scripts/09_llm_results.py --task multiclass        # results/llm_multiclass
  uv run python scripts/09_llm_results.py --task multiclass --test # results/llm_multiclass_test

08_llm_icl.py runs this automatically at the end. Outputs in the run folder
(<task> is binary or multiclass):

  RESULTS.md                    the write-up: tables, figures, notes
  <task>/predictions.parquet    05_evaluate.py format: one row per sampled flight,
                                <model>__p0.. columns for every LLM setting plus the
                                baseline, LR and HGB columns for the same flights
  <task>/summary.csv            scores() metrics + 95% CIs + LLM cost columns
  <task>/fold_metrics.csv       per month, as in 05_evaluate.py
  tables/*.csv                  the tables in RESULTS.md
  figures/*.png

Unparsed replies get the training class rates. Settings that did not finish
(deadline) are listed but left out of tables and figures. Rows ending in
"@think_subset" score every model on the smaller set of flights used for the
thinking budgets.
"""

import argparse
import json
import sys
import warnings
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.llm.icl import reference_probs
from src.ml_model.cohort import assert_same, write as write_cohort
from src.ml_model.folds import load_table, monthly_folds
from src.ml_model.metrics import day_bootstrap, scores
from src.ml_model.tasks import make_labels, n_classes
from src.utils.cli import require, run
from src.utils.constants import TARGET

ROOT = Path(__file__).resolve().parents[1]
REFS = {"baseline": "Hour × carrier baseline", "lr__t4_weather": "Logistic regression",
        "hgb__t4_weather": "Boosted trees"}
REF_STYLE = {"baseline": (":", "#8C96A3"), "lr__t4_weather": ("--", "#2F5FA8"),
             "hgb__t4_weather": ("-", "#2F5FA8")}
SUB = "@think_subset"

# Per-task settings. metrics[0] is the headline; each gets CIs, a table and a figure.
TASKS = {
    "binary": {
        "metrics": {"roc_auc": ("ROC AUC", "llm_auc_vs_examples", "auc_by_examples")},
        "think_table": "auc_by_thinking_budget",
        "calib": {"cls": 1, "file": "llm_calibration", "x": "Predicted P(15+ min late)",
                  "y": "Observed late rate"},
        "title": "# LLM in-context learning: results",
        "fig_title": "Can an LLM learn delays from examples?",
        "x_examples": "Example flights in the prompt (half late, half on time)",
        "examples": "half late and half on time",
        "rates": "late rate",
        "calib_note": "The examples are half late, so LLM probabilities are not expected to be "
                      "calibrated; ROC AUC (ranking) is the fair comparison.",
    },
    "multiclass": {
        "metrics": {"roc_auc_60+": ("ROC AUC, 60+ min late", "llm_auc60_vs_examples", "auc60_by_examples"),
                    "roc_auc_late15": ("ROC AUC, 15+ min late", "llm_auc15_vs_examples",
                                       "auc15_by_examples")},
        "think_table": "auc60_by_thinking_budget",
        "calib": {"cls": 2, "file": "llm_calibration_60plus", "x": "Predicted P(60+ min late)",
                  "y": "Observed 60+ rate"},
        "title": "# LLM in-context learning, multiclass (under 15 / 15–59 / 60+ min late): results",
        "fig_title": "Can an LLM learn delay classes from examples?",
        "x_examples": "Example flights in the prompt (one third per delay class)",
        "examples": "one third from each delay class",
        "rates": "class rates",
        "calib_note": "The examples are one third per class, so LLM probabilities are not expected "
                      "to be calibrated (log loss and Brier penalize that); the ranking AUCs for 60+ "
                      "and 15+ min are the fair comparison.",
    },
}


def label(model: str) -> str:
    tag = model.split(":")[-1].upper()
    return f"Gemma 4 {tag}" + (" (MoE)" if tag == "26B" else "")


def probs_of(pred: pd.DataFrame, m: str, n: int) -> np.ndarray:
    return pred[[f"{m}__p{c}" for c in range(n)]].to_numpy()


def day_ci(days, y, P, metric, n_boot, seed=0) -> tuple[float, float]:
    """95% interval of a scores() metric, resampling whole days."""
    groups = [np.flatnonzero(days == d) for d in np.unique(days)]
    rng = np.random.default_rng(seed)
    vals = [scores(y[r], P[r])[metric]
            for r in (np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
                      for _ in range(n_boot))]
    lo, hi = np.nanpercentile(vals, [2.5, 97.5])
    return float(lo), float(hi)


def build_predictions(rec: pd.DataFrame, ref_path: Path, task: str) -> pd.DataFrame:
    n = n_classes(task)
    df = load_table()
    if "flight_id" in rec:
        expected_ids = df.loc[rec["row"].to_numpy(), "flight_id"].to_numpy()
        if not np.array_equal(expected_ids, rec["flight_id"].to_numpy()):
            raise ValueError("saved LLM replies belong to different flight identities; do not reuse a stale run")
    rows = np.sort(rec["row"].unique())
    pred = df.loc[rows, ["flight_id", "FlightDate", "month_start", "sched_hour_local", TARGET]].copy()
    pred["y"] = make_labels(pred[TARGET].to_numpy(), task)
    folds = monthly_folds(df, "2025-01", "2026-12")
    ref = reference_probs(df, folds, pd.read_parquet(ref_path)).loc[rows]
    for m in REFS:
        if task == "binary":
            pred[f"{m}__p0"], pred[f"{m}__p1"] = 1 - ref[f"{m}__p1"], ref[f"{m}__p1"]
        else:
            for c in range(n):
                pred[f"{m}__p{c}"] = ref[f"{m}__p{c}"]
    for config, g in rec.groupby("config", sort=False):
        g = g.set_index("row")
        if task == "binary":
            p = g["p"].fillna(g["base_rate"]).reindex(rows)
            pred[f"{config}__p0"], pred[f"{config}__p1"] = 1 - p, p
        else:
            P = np.array([pr if isinstance(pr, list) else br for pr, br in zip(g["probs"], g["base_rates"])])
            P = pd.DataFrame(P, index=g.index).reindex(rows)
            for c in range(n):
                pred[f"{config}__p{c}"] = P[c].to_numpy()
    return pred


def config_stats(rec: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    n_months = len(cfg["months"])
    stats = rec.groupby("config", sort=False).agg(
        llm_model=("model", "first"), think=("think", "first"), k=("k", "first"),
        n_pred=("p", "size"), unparsed=("p", lambda p: p.isna().mean()),
        forced=("forced", "mean"), sec_per_pred=("wall_s", "mean"),
        output_tokens=("output_tokens", "mean"), max_prompt_tokens=("prompt_tokens", "max"))
    expected = np.where(stats["think"] == "off", cfg["n_off"], cfg["n_think"]) * n_months
    if cfg.get("all_test_flights"):
        expected_rows = {int(row) for rows in cfg["test_rows"].values() for row in rows}
        stats["complete"] = [set(rec.loc[rec["config"] == name, "row"]) == expected_rows for name in stats.index]
    else:
        stats["complete"] = stats["n_pred"] >= expected
    return stats


def summarize(pred, stats, n_boot, task):
    n, metrics = n_classes(task), list(TASKS[task]["metrics"])
    y_all = pred["y"].to_numpy()
    days_all = pred["FlightDate"].astype(str).to_numpy()
    months_all = pred["month_start"].to_numpy()
    hgb = probs_of(pred, "hgb__t4_weather", n)
    ok = stats[stats["complete"]]
    think_configs = ok.index[ok["think"] != "off"]
    think_rows = pred[[f"{c}__p1" for c in think_configs]].notna().all(axis=1).to_numpy() \
        if len(think_configs) else np.zeros(len(pred), bool)

    rows, fold_rows = [], []

    def score(models, sel, suffix=""):
        for m in models:
            P = probs_of(pred, m, n)
            s = sel & ~np.isnan(P[:, 1])
            y, Pm, days = y_all[s], P[s], days_all[s]
            row = {"model": m + suffix, **scores(y, Pm)}
            for metric in metrics:
                row[f"{metric}_lo"], row[f"{metric}_hi"] = day_ci(days, y, Pm, metric, n_boot)
            if m != "hgb__t4_weather":
                row[f"d_{metrics[0]}_vs_hgb_lo"], row[f"d_{metrics[0]}_vs_hgb_hi"] = day_bootstrap(
                    days, y, Pm, hgb[s], metrics[0], n_boot)
            if m in stats.index:
                row.update(stats.loc[m].to_dict())
            rows.append(row)
            for mo in np.unique(months_all[s]):
                f = s & (months_all == mo)
                fold_rows.append({"test_month": str(pd.Timestamp(mo).date()), "model": m + suffix,
                                  **scores(y_all[f], P[f])})

    off = list(ok.index[ok["think"] == "off"])
    score([*REFS, *off], np.ones(len(pred), bool))
    if think_rows.any():
        score([*REFS, *off, *think_configs], think_rows, SUB)
    return pd.DataFrame(rows), pd.DataFrame(fold_rows)


# ---------- figures ----------

def _refs(ax, s, metric, suffix=""):
    for m, name in REFS.items():
        if m + suffix in s.index:
            ls, c = REF_STYLE[m]
            v = s.loc[m + suffix, metric]
            ax.axhline(v, color=c, ls=ls, lw=1.3, label=f"{name} ({v:.3f})", zorder=1)


def _style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.25)


def _err(g, metric):
    """Error bar lengths; clipped at 0 because with few days the point estimate can
    fall outside its own bootstrap interval."""
    return [(g[metric] - g[f"{metric}_lo"]).clip(lower=0), (g[f"{metric}_hi"] - g[metric]).clip(lower=0)]


def figures(summary, pred, models, fig_dir: Path, task: str) -> dict[str, Path]:
    t = TASKS[task]
    primary = next(iter(t["metrics"]))
    fig_dir.mkdir(parents=True, exist_ok=True)
    s = summary.set_index("model")
    llm = summary.dropna(subset=["llm_model"]).astype({"k": int})
    full = llm[~llm["model"].str.endswith(SUB)]
    sub = llm[llm["model"].str.endswith(SUB)]
    colors = dict(zip(models, plt.cm.YlOrRd(np.linspace(0.35, 0.95, len(models)))))
    made = {}

    def save(fig, name):
        fig.tight_layout()
        made[name] = fig_dir / f"{name}.png"
        fig.savefig(made[name], dpi=200)
        plt.close(fig)

    # 1. AUC vs number of examples, thinking off (one figure per metric).
    shots = sorted(full["k"].unique())
    for metric, (metric_label, fig_name, _) in t["metrics"].items():
        fig, ax = plt.subplots(figsize=(8, 4.8))
        for m in models:
            g = full[(full["llm_model"] == m) & (full["think"] == "off")].sort_values("k")
            if g.empty:
                continue
            x = [shots.index(k) for k in g["k"]]
            ax.errorbar(x, g[metric], yerr=_err(g, metric),
                        marker="o", capsize=3, lw=2, color=colors[m], label=label(m), zorder=3)
        _refs(ax, s, metric)
        ax.axhline(0.5, color="black", lw=0.8, alpha=0.4)
        ax.text(len(shots) - 1, 0.502, "chance", fontsize=7, alpha=0.6, ha="right", va="bottom")
        ax.set_xticks(range(len(shots)), [str(k) for k in shots])
        ax.set_xlabel(t["x_examples"])
        ax.set_ylabel(f"{metric_label}  (95% CI, resampling days)")
        title = f"{t['fig_title']}  {int(s.loc['baseline', 'n'])} test flights"
        if task == "binary":
            ax.set_title(title)
        else:
            ax.set_title(f"Can an LLM rank {metric_label.split(', ')[-1]} flights?  "
                         f"{int(s.loc['baseline', 'n'])} test flights")
        ax.legend(frameon=False, fontsize=8, loc="center left", bbox_to_anchor=(1, 0.5))
        _style(ax)
        save(fig, fig_name)

    if sub.empty:
        return made

    # 2. Thinking budget: AUC vs budget, one panel per number of examples.
    metric_label = t["metrics"][primary][0]
    ks = sorted(sub.loc[sub["think"] != "off", "k"].unique())
    budgets = ["off"] + sorted({b for b in sub["think"] if b != "off"}, key=int)
    fig, axes = plt.subplots(1, len(ks), figsize=(4.3 * len(ks) + 2, 4.3), sharey=True, squeeze=False)
    for ax, k in zip(axes[0], ks):
        for m in models:
            g = sub[(sub["llm_model"] == m) & (sub["k"] == k)].set_index("think").reindex(budgets)
            if g[primary].isna().all():
                continue
            ax.errorbar(range(len(budgets)), g[primary], yerr=_err(g, primary),
                        marker="o", capsize=3, lw=2, color=colors[m], label=label(m), zorder=3)
        _refs(ax, s, primary, SUB)
        ax.set_xticks(range(len(budgets)), [b if b == "off" else f"{b} tokens" for b in budgets])
        ax.set_xlabel("Thinking budget")
        ax.set_title(f"{k} examples")
        _style(ax)
    axes[0][0].set_ylabel(f"{metric_label}  (95% CI)")
    axes[0][-1].legend(frameon=False, fontsize=8, loc="center left", bbox_to_anchor=(1, 0.5))
    fig.suptitle(f"Does thinking longer help?  {int(s.loc['baseline' + SUB, 'n'])} test flights")
    save(fig, "llm_thinking_budget")

    # 3. Accuracy vs time per prediction, every setting on the thinking subset.
    markers = dict(zip(budgets, ["o", "^", "s", "D", "P"]))
    fig, ax = plt.subplots(figsize=(8, 4.8))
    for m in models:
        for _, r in sub[sub["llm_model"] == m].iterrows():
            ax.scatter(r["sec_per_pred"], r[primary], color=colors[m], marker=markers[r["think"]],
                       s=25 + 4 * np.sqrt(r["k"]), edgecolor="black", lw=0.4, zorder=3)
    _refs(ax, s, primary, SUB)
    ax.set_xscale("log")
    ax.set_xlabel("Seconds per prediction on the Mac Studio (log scale)")
    ax.set_ylabel(metric_label)
    ax.set_title("Accuracy vs cost (marker = thinking budget, size = examples)")
    handles = [plt.Line2D([], [], color=colors[m], marker="o", ls="", label=label(m)) for m in models]
    handles += [plt.Line2D([], [], color="grey", marker=markers[b], ls="",
                           label=f"thinking {b}") for b in budgets]
    ref_h, _ = ax.get_legend_handles_labels()
    ax.legend(handles=handles + ref_h, frameon=False, fontsize=7, loc="center left", bbox_to_anchor=(1, 0.5))
    _style(ax)
    save(fig, "llm_accuracy_vs_cost")
    return made


def calibration_figure(summary, pred, fig_dir, task) -> tuple[Path, str]:
    t = TASKS[task]
    primary, cal = next(iter(t["metrics"])), t["calib"]
    full = summary.dropna(subset=["llm_model"])
    best = full[~full["model"].str.endswith(SUB)].sort_values(primary).iloc[-1]["model"]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4.2))
    y = (pred["y"].to_numpy() == cal["cls"]).astype(int)
    for m, name, c in [("hgb__t4_weather", "Boosted trees", "#2F5FA8"), (best, best, "#C8641A")]:
        p = pred[f"{m}__p{cal['cls']}"].to_numpy()
        fy, fx = calibration_curve(y, p, n_bins=10, strategy="quantile")
        a1.plot(fx, fy, marker="o", color=c, label=name)
        a2.hist(p, bins=40, range=(0, 1), alpha=0.6, color=c, label=name)
    a1.plot([0, 1], [0, 1], color="#8C96A3", ls="--", lw=1)
    a1.set(xlabel=cal["x"], ylabel=cal["y"], title="Calibration (deciles)")
    a2.set(xlabel=cal["x"], ylabel="Flights", title="Spread of predicted probabilities")
    for a in (a1, a2):
        a.legend(frameon=False, fontsize=8)
        _style(a)
    fig.tight_layout()
    path = fig_dir / f"{cal['file']}.png"
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path, best


# ---------- report ----------

def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def ci(r, metric="roc_auc") -> str:
    return f"{r[metric]:.3f} [{r[f'{metric}_lo']:.3f}, {r[f'{metric}_hi']:.3f}]"


def report(run_dir, cfg, summary, stats, figs, best, models, task) -> None:
    t = TASKS[task]
    metrics = t["metrics"]
    primary = next(iter(metrics))
    p_label = metrics[primary][0]
    s = summary.set_index("model")
    llm = summary.dropna(subset=["llm_model"]).astype({"k": int})
    full = llm[~llm["model"].str.endswith(SUB)]
    sub = llm[llm["model"].str.endswith(SUB)]
    tables = run_dir / "tables"
    tables.mkdir(exist_ok=True)

    refs = pd.DataFrame([{"model": REFS[m],
                          **{f"{metrics[x][0]} [95% CI]": ci(s.loc[m], x) for x in metrics},
                          "Brier": f"{s.loc[m, 'brier']:.3f}", "log loss": f"{s.loc[m, 'log_loss']:.3f}"}
                         for m in REFS])
    off = full[full["think"] == "off"]
    metric_tables = {}
    for metric, (_, _, csv_name) in metrics.items():
        auc = off.pivot_table(index="llm_model", columns="k", values=metric).reindex(models).dropna(how="all")
        auc_ci = off.assign(v=off.apply(lambda r: ci(r, metric), axis=1)) \
            .pivot(index="llm_model", columns="k", values="v").reindex(auc.index)
        auc.to_csv(tables / f"{csv_name}.csv")
        metric_tables[metric] = auc_ci.rename(index=label).rename(columns=lambda k: f"{k} ex.") \
            .reset_index(names="model").fillna("–")

    b = s.loc[best]
    hgb = s.loc["hgb__t4_weather"]
    if task == "binary":
        headline = [
            f"- Best LLM setting: **{label(b['llm_model'])}, {int(b['k'])} examples, thinking off: "
            f"ROC AUC {ci(b)}**.",
            f"- Boosted trees on the same {int(hgb['n'])} flights: "
            f"**{ci(hgb)}**; difference LLM − trees, 95% CI "
            f"[{b['d_roc_auc_vs_hgb_lo']:+.3f}, {b['d_roc_auc_vs_hgb_hi']:+.3f}].",
            f"- Hour × carrier baseline: {ci(s.loc['baseline'])}.",
        ]
    else:
        headline = [
            f"- Best LLM setting for 60+ min delays: **{label(b['llm_model'])}, {int(b['k'])} examples, "
            f"thinking off: {p_label} {ci(b, primary)}**; its ROC AUC for 15+ min: "
            f"{ci(b, 'roc_auc_late15')}.",
            f"- Boosted trees on the same {int(hgb['n'])} flights: **{p_label} {ci(hgb, primary)}**, "
            f"15+ min {ci(hgb, 'roc_auc_late15')}; difference LLM − trees (60+), 95% CI "
            f"[{b[f'd_{primary}_vs_hgb_lo']:+.3f}, {b[f'd_{primary}_vs_hgb_hi']:+.3f}].",
            f"- Hour × carrier baseline: {p_label} {ci(s.loc['baseline'], primary)}.",
        ]
    if cfg["think_budgets"]:
        think_line = (f"- Thinking budgets: {', '.join(map(str, cfg['think_budgets']))} tokens at "
                      f"{', '.join(map(str, cfg['think_shots']))} examples, on {cfg['n_think']} flights per "
                      "month. If the model runs out of budget before answering, a follow-up hands back its "
                      "reasoning and asks for the probability only.")
    else:
        think_line = "- Thinking: off for every setting."
    nested = "(the 16 examples include the 4)" if task == "binary" else "(the 15 examples include the 3)"
    lines = [
        t["title"],
        "",
        f"Generated {datetime.now():%Y-%m-%d %H:%M} by `scripts/09_llm_results.py` from `raw.jsonl`.",
        "",
        "## Headline",
        "",
        *headline,
        "",
        "## Setup",
        "",
        f"- Models: {', '.join(label(m) for m in models)} (Ollama, temperature 0).",
        f"- Test flights: {'all reference flights; nominal per-month cap unused' if cfg.get('all_test_flights') else str(cfg['n_off']) + ' random flights per month'} × {len(cfg['months'])} months "
        f"({cfg['months'][0]} .. {cfg['months'][-1]}), the same folds as `05_evaluate.py`.",
        f"- Examples: {', '.join(map(str, cfg['shots']))}, drawn from the {cfg['example_months']} months "
        f"before each test month (labels already known), {t['examples']}, nested {nested}.",
        "- Features: the same honest t1–t4 features as the trees, as CSV rows; the prompt states the "
        f"training {t['rates']}.",
        think_line,
        "- 95% CIs resample whole days (flights on one day share weather and congestion). Unparsed "
        f"replies get the training {t['rates']}.",
        "",
        "## 1. Accuracy vs number of examples (thinking off)",
        "",
    ]
    for metric, (metric_label, fig_name, _) in metrics.items():
        name = "AUC vs examples" if task == "binary" else f"{metric_label} vs examples"
        lines += [f"![{name}](figures/{figs[fig_name].name})", "",
                  f"{metric_label} [95% CI]:", "", md_table(metric_tables[metric]), ""]
    lines += [
        "Trained models on the same flights:",
        "",
        md_table(refs),
        "",
    ]
    if "llm_thinking_budget" in figs:
        th = sub[sub["k"].isin(cfg["think_shots"])].copy()
        th["setting"] = th["k"].astype(str) + " ex., think " + th["think"]
        order = [f"{k} ex., think {b}" for k in cfg["think_shots"]
                 for b in ["off", *map(str, cfg["think_budgets"])]]
        t2 = th.pivot(index="llm_model", columns="setting", values=primary).reindex(
            index=models, columns=[c for c in order if c in set(th["setting"])]).dropna(how="all")
        t2.to_csv(tables / f"{t['think_table']}.csv")
        hgb_sub = s.loc["hgb__t4_weather" + SUB, primary]
        lines += [
            "## 2. Thinking budget",
            "",
            f"![Thinking budget](figures/{figs['llm_thinking_budget'].name})",
            "",
            f"{p_label} on the {int(s.loc['baseline' + SUB, 'n'])}-flight subset "
            f"(boosted trees on these flights: {hgb_sub:.3f}):",
            "",
            md_table(t2.map(lambda v: "–" if pd.isna(v) else f"{v:.3f}").rename(index=label).reset_index(names="model")),
            "",
            "## 3. Accuracy vs cost",
            "",
            f"![Accuracy vs cost](figures/{figs['llm_accuracy_vs_cost'].name})",
            "",
        ]
    cost = stats[stats["complete"]].reset_index()
    cost = cost.assign(model=cost["llm_model"].map(label)).sort_values(["think", "k"], key=lambda c: c.map(
        lambda v: -1 if v == "off" else int(v)) if c.name == "think" else c)
    cost_tbl = cost[["model", "k", "think", "n_pred", "sec_per_pred", "output_tokens", "max_prompt_tokens",
                     "unparsed", "forced"]]
    cost_tbl.to_csv(tables / "cost_and_quality.csv", index=False)
    fmt = cost_tbl.assign(sec_per_pred=cost_tbl["sec_per_pred"].map("{:.2f}".format),
                          output_tokens=cost_tbl["output_tokens"].map("{:.0f}".format),
                          unparsed=cost_tbl["unparsed"].map("{:.1%}".format),
                          forced=cost_tbl["forced"].map("{:.0%}".format))
    cal_file = t["calib"]["file"]
    lines += [
        "## 4. Calibration: best LLM setting vs boosted trees" + ("" if task == "binary" else " (P(60+ min))"),
        "",
        f"![Calibration](figures/{figs[cal_file].name})",
        "",
        f"Brier score: LLM {b['brier']:.3f} vs trees {hgb['brier']:.3f}; "
        f"log loss: {b['log_loss']:.3f} vs {hgb['log_loss']:.3f}. {t['calib_note']}",
        "",
        "## 5. Cost and reply quality per setting",
        "",
        "Seconds per prediction are wall-clock on the Mac Studio with the shared prompt prefix cached; "
        "`forced` = share of thinking replies that needed the follow-up request.",
        "",
        md_table(fmt),
        "",
    ]
    incomplete = stats[~stats["complete"]]
    if len(incomplete):
        lines += ["## Not finished", "",
                  "These settings stopped at the deadline and are left out above; rerun "
                  "`08_llm_icl.py` to finish them:", ""]
        lines += [f"- `{c}`: {int(r['n_pred'])} predictions" for c, r in incomplete.iterrows()]
        lines += [""]
    lines += ["## Files", "",
              f"- `{task}/predictions.parquet`, `{task}/summary.csv`, `{task}/fold_metrics.csv`: same format "
              f"as `results/{task}/` from `05_evaluate.py`",
              "- `tables/*.csv`: the tables above", "- `figures/*.png`", "- `raw.jsonl`: every reply",
              "- `run_config.json`: settings and the planned evaluation rows", ""]
    (run_dir / "RESULTS.md").write_text("\n".join(lines))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=tuple(TASKS), default="binary")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--n-boot", type=int, default=300)
    ap.add_argument("--reference", type=Path, help="default: results/<task>/predictions.parquet")
    args = ap.parse_args()
    warnings.simplefilter("ignore")
    task = args.task
    reference = args.reference or ROOT / "results" / task / "predictions.parquet"
    name = "llm" if task == "binary" else f"llm_{task}"
    run_dir = ROOT / "results" / (f"{name}_test" if args.test else name)
    out = run_dir / task

    run_flag = " --test" if args.test else ""
    cfg = json.loads(require(run_dir / "run_config.json",
                             f"run scripts/08_llm_icl.py{run_flag} --task {task} first").read_text())
    require(run_dir / "raw.jsonl", f"run scripts/08_llm_icl.py{run_flag} --task {task} first")
    require(reference, f"run scripts/04_select.py --task {task}, then 05_evaluate.py --task {task}")
    out.mkdir(parents=True, exist_ok=True)
    if cfg.get("task", "binary") != task:
        sys.exit(f"{run_dir} holds a {cfg.get('task', 'binary')} run; pass --task {cfg.get('task', 'binary')}")
    rec = pd.read_json(run_dir / "raw.jsonl", lines=True).drop_duplicates(["config", "row"], keep="last")
    models = [m for m in cfg["models"] if m in set(rec["model"])]
    pred = build_predictions(rec, reference, task)
    stats = config_stats(rec, cfg)
    summary, folds = summarize(pred, stats, args.n_boot, task)
    if cfg.get("all_test_flights"):
        assert_same(pd.read_parquet(reference), pred, "LLM results")
        if not stats["complete"].all():
            raise ValueError("full-cohort LLM inference is incomplete; resume 08 before publishing")
    pred.to_parquet(out / "predictions.parquet")
    write_cohort(out / "cohort.json", pred)
    summary.to_csv(out / "summary.csv", index=False)
    folds.to_csv(out / "fold_metrics.csv", index=False)
    figs = figures(summary, pred, models, run_dir / "figures", task)
    cal_path, best = calibration_figure(summary, pred, run_dir / "figures", task)
    figs[TASKS[task]["calib"]["file"]] = cal_path
    report(run_dir, cfg, summary, stats, figs, best, models, task)
    print(f"wrote {run_dir}/RESULTS.md, {task}/, tables/, figures/ ({', '.join(figs)})")


if __name__ == "__main__":
    run(main)
