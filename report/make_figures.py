"""Regenerate the report's tier-ablation figure from the verified results snapshot.

  uv run python report/make_figures.py

Reads docs/modeling/CURRENT_RESULTS.json (written by scripts/12_verify_results.py),
so the figure always matches the verified 70,055-flight evaluation.
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "report" / "figures"

# Dashboard palette (validated for colour-vision deficiency on the light surface).
SURFACE, INK, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#898781", "#e1e0d9"
LR, TREES = "#eb6834", "#2a78d6"
TIERS = [("t1_schedule", "Schedule"), ("t2_airport_today", "+ PIT today"),
         ("t3_inbound", "+ Inbound aircraft"), ("t4_weather", "+ Weather")]


def main() -> None:
    snapshot = json.loads((ROOT / "docs/modeling/CURRENT_RESULTS.json").read_text())
    auc = {row["model"]: row["roc_auc"] for row in snapshot["summary_binary"]}
    n = snapshot["meta"]["n_flights"]

    fig, ax = plt.subplots(figsize=(7.2, 3.6), dpi=200)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    width, gap = 0.36, 0.03
    groups = [label for _, label in TIERS] + ["Leaky control"]
    for i, (key, _) in enumerate(TIERS):
        for offset, family, color in ((-1, "lr", LR), (1, "hgb", TREES)):
            value = auc[f"{family}__{key}"]
            x = i + offset * (width + gap) / 2
            ax.bar(x, value - 0.5, width, bottom=0.5, color=color, edgecolor=SURFACE, linewidth=1)
            ax.text(x, value + 0.004, f"{value:.3f}", ha="center", va="bottom", fontsize=7.5, color=INK)
    leaky = auc["hgb__t4_LEAKY"]
    x = len(TIERS)
    ax.bar(x, leaky - 0.5, width, bottom=0.5, color=SURFACE, edgecolor=TREES, hatch="////", linewidth=1.2)
    ax.text(x, leaky + 0.004, f"{leaky:.3f}", ha="center", va="bottom", fontsize=7.5, color=INK)

    base = auc["baseline"]
    ax.axhline(base, color=MUTED, linestyle=(0, (4, 3)), linewidth=1.2, zorder=0)

    ax.set_xticks(range(len(groups)), groups, fontsize=8.5, color=INK)
    ax.set_ylim(0.5, 0.92)
    ax.set_ylabel("Test ROC-AUC (0.5 = chance)", fontsize=8.5, color="#52514e")
    ax.tick_params(axis="y", labelsize=8, colors="#52514e", length=0)
    ax.tick_params(axis="x", length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#c3c2b7")
    handles = [plt.Rectangle((0, 0), 1, 1, color=LR), plt.Rectangle((0, 0), 1, 1, color=TREES),
               plt.Rectangle((0, 0), 1, 1, facecolor=SURFACE, edgecolor=TREES, hatch="////"),
               plt.Line2D([0], [0], color=MUTED, linestyle=(0, (4, 3)), linewidth=1.2)]
    ax.legend(handles, ["Logistic regression", "Boosted trees", "Trees, past-cutoff information",
                        f"Hour × carrier baseline ({base:.3f})"],
              loc="upper left", fontsize=7.5, frameon=False, ncol=2)
    ax.set_title(f"Cumulative feature tiers, {n:,} test flights (Jan 2025 – Aug 2026)",
                 fontsize=9, color=INK, loc="left")
    fig.tight_layout()
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "feature-tier-ablation.png", facecolor=SURFACE)
    print(f"wrote {OUT / 'feature-tier-ablation.png'}")


if __name__ == "__main__":
    main()
