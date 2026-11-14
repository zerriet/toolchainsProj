"""Regenerate every figure used in the talk and the report from results/.

  uv run python scripts/06_figures.py

Reads results/binary/* and results/multiclass/* written by 05_evaluate.py and
writes PNGs to results/figures/.
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
FIG = RES / "figures"
TIERS = ["t1_schedule", "t2_airport_today", "t3_inbound", "t4_weather"]
LABELS = ["Schedule", "+ PIT today", "+ Inbound", "+ Weather"]
BLUE, GREY, ORANGE, LIGHT = "#2F5FA8", "#8C96A3", "#C8641A", "#6E9BD8"


def tier_bars(summary: pd.DataFrame, metric: str, ylabel: str, path: Path, lower_is_better=False):
    base = summary.set_index("model").loc["baseline", metric]
    hgb = [summary.set_index("model").loc[f"hgb__{t}", metric] for t in TIERS]
    lr = [summary.set_index("model").loc[f"lr__{t}", metric] for t in TIERS]
    leak = summary.set_index("model").loc["hgb__t4_LEAKY", metric]
    x = np.arange(len(TIERS))
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.bar(x - 0.2, lr, 0.4, color=LIGHT, label="Logistic regression")
    ax.bar(x + 0.2, hgb, 0.4, color=BLUE, label="Boosted trees")
    ax.bar(len(TIERS) + 0.2, leak, 0.4, color=ORANGE, hatch="//", edgecolor="white",
           label="Boosted trees, leaky (ignores cutoff)")
    ax.axhline(base, color=GREY, ls="--", lw=1.5, label=f"Hour × carrier baseline ({base:.3f})")
    for xi, v in zip(x + 0.2, hgb):
        ax.text(xi, v, f"{v:.3f}", ha="center", va="bottom", fontsize=9)
    ax.text(len(TIERS) + 0.2, leak, f"{leak:.3f}", ha="center", va="bottom", fontsize=9)
    ax.set_xticks([*x, len(TIERS) + 0.2], [*LABELS, "Leaky"])
    lo = min(base, *hgb, *lr, leak)
    hi = max(base, *hgb, *lr, leak)
    ax.set_ylim(lo - 0.15 * (hi - lo) if not lower_is_better else lo * 0.97,
                hi + 0.15 * (hi - lo) if not lower_is_better else hi * 1.03)
    ax.set_ylabel(ylabel + (" (lower is better)" if lower_is_better else ""))
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    made = []

    b_dir = RES / "binary"
    if (b_dir / "summary.csv").is_file():
        s = pd.read_csv(b_dir / "summary.csv")
        p = pd.read_parquet(b_dir / "predictions.parquet")
        f = pd.read_csv(b_dir / "fold_metrics.csv")
        tier_bars(s, "roc_auc", "ROC-AUC, P(delay ≥ 15 min)", FIG / "binary_auc_by_tier.png")
        made.append("binary_auc_by_tier.png")

        fig, ax = plt.subplots(figsize=(4.6, 4.4))
        for m, color, label in (("baseline", GREY, "Baseline"), ("hgb__t4_weather", BLUE, "Boosted trees, t1–t4")):
            fy, fp = calibration_curve(p["y"], p[f"{m}__p1"], n_bins=10, strategy="quantile")
            ax.plot(fp, fy, "o-", color=color, label=label)
        ax.plot([0, 1], [0, 1], ":", color="black", lw=1)
        ax.set(xlabel="Predicted P(delay ≥ 15 min)", ylabel="Observed share late", xlim=(0, 1), ylim=(0, 1))
        ax.legend(frameon=False)
        fig.tight_layout(); fig.savefig(FIG / "binary_reliability.png", dpi=200); plt.close(fig)
        made.append("binary_reliability.png")

        fig, ax = plt.subplots(figsize=(8, 3.6))
        for m, color, label in (("baseline", GREY, "Baseline"), ("hgb__t4_weather", BLUE, "Boosted trees, t1–t4")):
            g = f[f.model == m].sort_values("test_month")
            ax.plot(pd.to_datetime(g.test_month), g.roc_auc, "o-", color=color, label=label)
        ax.set_ylabel("ROC-AUC per test month"); ax.legend(frameon=False)
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout(); fig.savefig(FIG / "binary_auc_by_month.png", dpi=200); plt.close(fig)
        made.append("binary_auc_by_month.png")

        fig, ax = plt.subplots(figsize=(5.2, 3.8))
        idx = s.set_index("model")
        groups = [("Before 09:00", "roc_auc_before_9am"), ("After 09:00", "roc_auc_after_9am")]
        x = np.arange(2)
        ax.bar(x - 0.2, [idx.loc["baseline", c] for _, c in groups], 0.4, color=GREY, label="Baseline")
        ax.bar(x + 0.2, [idx.loc["hgb__t4_weather", c] for _, c in groups], 0.4, color=BLUE, label="Boosted trees, t1–t4")
        for xi, (_, c) in zip(x, groups):
            ax.text(xi - 0.2, idx.loc["baseline", c], f"{idx.loc['baseline', c]:.3f}", ha="center", va="bottom", fontsize=9)
            ax.text(xi + 0.2, idx.loc["hgb__t4_weather", c], f"{idx.loc['hgb__t4_weather', c]:.3f}", ha="center", va="bottom", fontsize=9)
        ax.set_xticks(x, [g for g, _ in groups]); ax.set_ylim(0.5, 0.95); ax.set_ylabel("ROC-AUC")
        ax.legend(frameon=False, fontsize=8); ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout(); fig.savefig(FIG / "binary_morning.png", dpi=200); plt.close(fig)
        made.append("binary_morning.png")

    m_dir = RES / "multiclass"
    if (m_dir / "summary.csv").is_file():
        s = pd.read_csv(m_dir / "summary.csv").set_index("model")
        p = pd.read_parquet(m_dir / "predictions.parquet")
        classes = [("15-59", "15–59 min"), ("60+", "60+ min")]
        fig, ax = plt.subplots(figsize=(7.5, 4.2))
        x = np.arange(len(TIERS))
        for i, (c, label) in enumerate(classes):
            vals = [s.loc[f"hgb__{t}", f"roc_auc_{c}"] for t in TIERS]
            ax.plot(x, vals, "o-", color=[LIGHT, BLUE][i], label=f"Boosted trees: {label}")
            ax.axhline(s.loc["baseline", f"roc_auc_{c}"], color=[LIGHT, BLUE][i], ls="--", lw=1,
                       label=f"Baseline: {label}")
        ax.set_xticks(x, LABELS); ax.set_ylabel("One-vs-rest ROC-AUC")
        ax.legend(frameon=False, fontsize=8); ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout(); fig.savefig(FIG / "multiclass_auc_by_tier.png", dpi=200); plt.close(fig)
        made.append("multiclass_auc_by_tier.png")

        fig, axes = plt.subplots(1, 3, figsize=(10, 3.4), sharey=True)
        for c, ax in enumerate(axes):
            for m, color, label in (("baseline", GREY, "Baseline"), ("hgb__t4_weather", BLUE, "Boosted trees")):
                fy, fp = calibration_curve((p["y"] == c).astype(int), p[f"{m}__p{c}"], n_bins=10, strategy="quantile")
                ax.plot(fp, fy, "o-", color=color, label=label, ms=4)
            ax.plot([0, 1], [0, 1], ":", color="black", lw=1)
            ax.set_title(["Under 15 min", "15–59 min", "60+ min"][c], fontsize=10)
            ax.set_xlabel("Predicted probability")
        axes[0].set_ylabel("Observed share"); axes[0].legend(frameon=False, fontsize=8)
        fig.tight_layout(); fig.savefig(FIG / "multiclass_reliability.png", dpi=200); plt.close(fig)
        made.append("multiclass_reliability.png")

        b = RES / "binary" / "predictions.parquet"
        if b.is_file():
            pb = pd.read_parquet(b)
            late_multi = p["hgb__t4_weather__p1"] + p["hgb__t4_weather__p2"]
            fig, ax = plt.subplots(figsize=(4.4, 4.2))
            ax.hexbin(pb["hgb__t4_weather__p1"], late_multi, gridsize=40, bins="log", cmap="Blues")
            ax.plot([0, 1], [0, 1], ":", color="black", lw=1)
            ax.set(xlabel="P(≥15) from binary model", ylabel="P(15–59) + P(60+) from 3-class model")
            fig.tight_layout(); fig.savefig(FIG / "binary_vs_multiclass.png", dpi=200); plt.close(fig)
            made.append("binary_vs_multiclass.png")

    print("wrote", ", ".join(made) if made else "nothing (run 05_evaluate.py first)")


if __name__ == "__main__":
    main()
