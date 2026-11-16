"""Metrics for the binary and the three-class task, and a day-level bootstrap.

Flights on the same day share weather and congestion, so they are not
independent samples. The bootstrap resamples whole days (Lecture 9: grouped rows).
"""

import numpy as np
from sklearn.metrics import average_precision_score, log_loss, roc_auc_score

from .tasks import CLASS_NAMES

EPS = 1e-12


def brier(y: np.ndarray, probs: np.ndarray) -> float:
    """Mean squared error of the probability vector (binary: of P(class 1))."""
    onehot = np.eye(probs.shape[1])[y]
    if probs.shape[1] == 2:
        return float(np.mean((probs[:, 1] - y) ** 2))
    return float(np.mean(np.sum((probs - onehot) ** 2, axis=1)))


def _safe(fn, *args):
    try:
        return float(fn(*args))
    except ValueError:  # one class absent in a small subset
        return float("nan")


def scores(y: np.ndarray, probs: np.ndarray) -> dict:
    probs = np.clip(probs, EPS, 1 - EPS)
    probs = probs / probs.sum(axis=1, keepdims=True)
    k = probs.shape[1]
    out = {"n": int(len(y)), "log_loss": log_loss(y, probs, labels=list(range(k))),
           "brier": brier(y, probs)}
    if k == 2:
        out.update(pos_rate=float(y.mean()), roc_auc=_safe(roc_auc_score, y, probs[:, 1]),
                   pr_auc=_safe(average_precision_score, y, probs[:, 1]))
        return out
    late = probs[:, 1:].sum(axis=1)  # P(>= 15 min) implied by the class probabilities
    out["roc_auc_late15"] = _safe(roc_auc_score, (y >= 1).astype(int), late)
    for c, name in enumerate(CLASS_NAMES):
        is_c = (y == c).astype(int)
        out[f"share_{name}"] = float(is_c.mean())
        out[f"roc_auc_{name}"] = _safe(roc_auc_score, is_c, probs[:, c])
        out[f"pr_auc_{name}"] = _safe(average_precision_score, is_c, probs[:, c])
    out["macro_roc_auc"] = float(np.nanmean([out[f"roc_auc_{n}"] for n in CLASS_NAMES]))
    out["macro_pr_auc"] = float(np.nanmean([out[f"pr_auc_{n}"] for n in CLASS_NAMES]))
    return out


def day_bootstrap(days: np.ndarray, y: np.ndarray, model: np.ndarray, base: np.ndarray,
                  metric: str, n_boot: int = 300, seed: int = 0) -> tuple[float, float]:
    """95% interval of metric(model) - metric(baseline), resampling whole days."""
    groups = {d: np.flatnonzero(days == d) for d in np.unique(days)}
    keys = np.array(list(groups))
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(n_boot):
        rows = np.concatenate([groups[d] for d in rng.choice(keys, len(keys))])
        diffs.append(scores(y[rows], model[rows])[metric] - scores(y[rows], base[rows])[metric])
    lo, hi = np.nanpercentile(diffs, [2.5, 97.5])
    return float(lo), float(hi)
