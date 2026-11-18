"""Export the results the dashboard shows, as small JSON files.

  uv run python scripts/10_export_dashboard.py

Needs 05_evaluate.py --task binary (and 02_prepare_data.py for the per-flight
filters). Uses 04_select.py and 08_llm_icl.py output when present. Writes
UI/public/data/:

  meta.json                 counts, test months, which optional parts exist
  summary_binary.json       results/binary/summary.csv
  summary_multiclass.json   results/multiclass/summary.csv, when present
  fold_metrics_binary.json  results/binary/fold_metrics.csv
  flights_binary.json       one entry per test flight: filters, outcome, probabilities
  selection.json            2024 selection candidates and the chosen settings
  pipeline.json             rows at each pipeline step, manifest settings
  llm.json                  results/llm (or results/llm_test) summary
  data.js                   all of the above in one script, for UI/index.html
                            (loads from file:// without a server)

With --public --out DIR it writes only aggregates for the hosted dashboard:
no per-flight file, no data.js, no flight IDs. explore_slices.json replaces
flights_binary.json with pre-computed one-filter slices for the Explore page.
"""

import argparse
import hashlib
import importlib.metadata
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.ml_model.folds import load_table
from src.ml_model.cohort import assert_same, describe, require_months
from src.ml_model.metrics import scores
from src.utils.cli import PipelineError, run
from src.utils.cli import require
from src.utils.constants import MANIFEST_PATH, PROJECT_ROOT, ROW_COUNTS_PATH

RESULTS = PROJECT_ROOT / "results"
OUT = PROJECT_ROOT / "UI" / "public" / "data"
WEATHER_FLAGS = ["wx_rain", "wx_snow", "wx_thunder", "wx_fog_mist"]


def records(df: pd.DataFrame) -> list[dict]:
    """Rows as dicts with NaN as null."""
    return json.loads(df.to_json(orient="records"))


def commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              cwd=PROJECT_ROOT, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def flights(pred: pd.DataFrame, models: list[str]) -> dict:
    # predictions.parquet keeps load_table()'s index, so the features join back by index.
    table = load_table().loc[pred.index]
    return {
        "flight_id": pred["flight_id"].tolist(),
        "date": pd.to_datetime(pred["FlightDate"]).dt.strftime("%Y-%m-%d").tolist(),
        "hour": pred["sched_hour_local"].astype(int).tolist(),
        "carrier": table["Reporting_Airline"].astype(str).tolist(),
        "dest": table["Dest"].astype(str).tolist(),
        "inbound": table["in_status"].astype(str).tolist(),
        "first_flight": table["first_flight_of_day"].astype(int).tolist(),
        "bad_weather": (table[WEATHER_FLAGS].fillna(0).sum(axis=1) > 0).astype(int).tolist(),
        "y": pred["y"].astype(int).tolist(),
        "delay": pred["dep_delay_minutes"].round(0).tolist(),
        # Preserve precision: rounded tail probabilities materially change log loss.
        "p": {m: pred[f"{m}__p1"].to_numpy().tolist() for m in models},
    }


# Mirrors UI/app/explore/page.tsx: slices too small to read are not published.
MIN_FLIGHTS, MIN_LATE = 200, 10
HOUR_BANDS = {"early": (0, 9), "late_morning": (9, 12), "afternoon": (12, 17), "evening": (17, 24)}
CURVE_MODELS = ("hgb__t4_weather", "lr__t4_weather", "baseline")
CALIBRATION_MODELS = ("hgb__t4_weather", "baseline")


def roc_points(y: np.ndarray, p: np.ndarray, max_points: int = 120) -> list[list[float]]:
    """Same points as rocCurve() in UI/lib/metrics.ts: one per distinct score, thinned by index."""
    order = np.argsort(-p, kind="stable")
    ys, ps = y[order], p[order]
    tp, fp = np.cumsum(ys), np.cumsum(1 - ys)
    ends = np.flatnonzero(np.append(ps[1:] != ps[:-1], True))
    fpr = np.concatenate([[0.0], fp[ends] / (len(y) - y.sum())])
    tpr = np.concatenate([[0.0], tp[ends] / y.sum()])
    if len(fpr) > max_points:
        step = (len(fpr) - 1) / (max_points - 1)
        keep = np.floor(np.arange(max_points) * step + 0.5).astype(int)  # Math.round
        fpr, tpr = fpr[keep], tpr[keep]
    return [[round(float(a), 4), round(float(b), 4)] for a, b in zip(fpr, tpr)]


def calibration_bins(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[list[float]]:
    """Same equal-count bins as calibration() in UI/lib/metrics.ts: [predicted, observed, n]."""
    order = np.argsort(p, kind="stable")
    n, size = len(order), max(1, len(order) // bins)
    out, start = [], 0
    while start < n:
        end = n if start + size >= n - size / 2 else start + size
        rows = order[start:end]
        out.append([round(float(p[rows].mean()), 4), round(float(y[rows].mean()), 4), int(len(rows))])
        if end >= n:
            break
        start += size
    return out


def explore_slices(pred: pd.DataFrame, models: list[str]) -> dict:
    """Explore-page numbers for every one-filter slice, so no flight rows are published."""
    table = load_table().loc[pred.index]
    hour = pred["sched_hour_local"].astype(int).to_numpy()
    bad = (table[WEATHER_FLAGS].fillna(0).sum(axis=1) > 0).to_numpy()
    first = table["first_flight_of_day"].astype(int).to_numpy() == 1
    carrier = table["Reporting_Airline"].astype(str).to_numpy()
    inbound = table["in_status"].astype(str).to_numpy()
    month = pd.to_datetime(pred["month_start"]).dt.strftime("%Y-%m").to_numpy()
    y = pred["y"].astype(int).to_numpy()
    probs = {m: pred[f"{m}__p1"].to_numpy(float) for m in models}

    masks = {("all", "all"): np.ones(len(y), bool)}
    masks.update({("month", m): month == m for m in sorted(set(month))})
    by_count = pd.Series(carrier).value_counts()
    masks.update({("carrier", c): carrier == c for c in by_count.index})
    masks.update({("hour", band): (hour >= lo) & (hour < hi) for band, (lo, hi) in HOUR_BANDS.items()})
    masks.update({("inbound", s): inbound == s for s in ("arrived", "airborne", "overdue", "not_due", "none")})
    masks.update({("weather", "bad"): bad, ("weather", "clear"): ~bad,
                  ("first_flight", "yes"): first, ("first_flight", "no"): ~first})

    slices = []
    for (dimension, value), mask in masks.items():
        ys = y[mask]
        entry = {"dimension": dimension, "value": value, "n": int(mask.sum()), "late": int(ys.sum())}
        if entry["n"] >= MIN_FLIGHTS and entry["late"] >= MIN_LATE:
            entry["metrics"] = {}
            for m in models:
                p1 = probs[m][mask]
                s = scores(ys, np.column_stack([1 - p1, p1]))
                entry["metrics"][m] = {k: round(s[k], 6) for k in ("roc_auc", "pr_auc", "brier", "log_loss")}
            entry["roc"] = {m: roc_points(ys, probs[m][mask]) for m in CURVE_MODELS}
            entry["calibration"] = {m: calibration_bins(ys, probs[m][mask]) for m in CALIBRATION_MODELS}
        slices.append(entry)
    return {"min_flights": MIN_FLIGHTS, "min_late": MIN_LATE, "total": len(y), "models": models,
            "carriers": by_count.astype(int).to_dict(), "slices": slices}


def selection() -> dict | None:
    path = RESULTS / "selection.csv"
    if not path.exists():
        return None
    cand = pd.read_csv(path).query("task == 'binary'")
    months = pd.read_csv(RESULTS / "selection_folds.csv").query("task == 'binary'")
    months = months.groupby(["model", "params"]).size().rename("months").reset_index()
    cand = cand.merge(months, on=["model", "params"], how="left")
    params = pd.DataFrame([json.loads(p) for p in cand["params"]], index=cand.index)
    cand = pd.concat([cand.drop(columns=["task", "params"]), params], axis=1)
    chosen_path = RESULTS / "selection.json"
    chosen = json.loads(chosen_path.read_text()).get("binary") if chosen_path.exists() else None
    return {"candidates": records(cand), "chosen": chosen}


def pipeline() -> dict | None:
    if not ROW_COUNTS_PATH.exists():
        return None
    steps = pd.read_csv(ROW_COUNTS_PATH, keep_default_na=False)
    # Notes can hold absolute local paths; keep only the file name.
    steps["note"] = [Path(n).name if n.startswith("/") else n for n in steps["note"]]
    out = {"steps": records(steps)}
    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text())
        out["manifest"] = {
            "created_utc": manifest["created_utc"],
            "code": {k: manifest["code"].get(k) for k in ("commit", "uncommitted_source_changes")},
            "settings": manifest["settings"],
        }
    return out


def llm(reference: pd.DataFrame, task="binary") -> dict | None:
    folder = RESULTS / ("llm" if task == "binary" else "llm_multiclass")
    path = folder / task / "predictions.parquet"
    if not path.exists():
        return None
    pred = pd.read_parquet(path)
    assert_same(reference, pred, "LLM")
    config = json.loads((folder / "run_config.json").read_text())
    if not config.get("all_test_flights") or config.get("test"):
        raise PipelineError("LLM export requires a completed --all-test-flights run, not a sampled or test run")
    summary = pd.read_csv(folder / task / "summary.csv")
    if not summary["n"].eq(len(reference)).all():
        raise PipelineError("LLM summary contains subset metrics; finish the full-cohort run")
    config.pop("test_rows", None)
    return {"source": f"results/{folder.name}", "test_run": False, "summary": records(summary),
            "config": config, "cohort": describe(pred)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--unified", action="store_true", help="require 20 months, multiclass and MLP on exactly the binary test flights")
    ap.add_argument("--allow-pending-llm", action="store_true", help="publish trained results with an explicit pending LLM status")
    ap.add_argument("--public", action="store_true", help="aggregates only, for the hosted dashboard (needs --out)")
    ap.add_argument("--out", type=Path, default=OUT, help="output folder (default UI/public/data)")
    args = ap.parse_args()
    if args.public and args.out.resolve() == OUT.resolve():
        raise PipelineError("--public must write to its own folder (e.g. --out UI/public-export); UI/public/data feeds the local deck")
    binary = RESULTS / "binary"
    require(binary / "predictions.parquet", "run scripts/05_evaluate.py --task binary")
    pred = pd.read_parquet(binary / "predictions.parquet")
    summary = pd.read_csv(binary / "summary.csv")
    folds = pd.read_csv(binary / "fold_metrics.csv")
    cohort = describe(pred)
    table = load_table()
    assert_same(table.loc[pred.index], pred, "feature table behind the binary predictions")
    if args.unified:
        require_months(pred, "2025-01", "2026-08")
        if len(cohort["test_months"]) != 20:
            raise PipelineError("unified results require exactly 2025-01 through 2026-08")
    multi_path = RESULTS / "multiclass" / "predictions.parquet"
    mlp_path = RESULTS / "mlp" / "predictions.parquet"
    if args.unified:
        require(multi_path, "run scripts/05_evaluate.py --task multiclass")
        require(mlp_path, "run scripts/08_mlp.py")
    multi_summary = None
    multi_info = None
    if multi_path.exists():
        multi = pd.read_parquet(multi_path)
        assert_same(pred, multi, "multiclass")
        multi_summary = records(pd.read_csv(multi_path.parent / "summary.csv"))
        aligned = multi.set_index("flight_id").loc[pred.flight_id]
        late = aligned["hgb__t4_weather__p1"].to_numpy() + aligned["hgb__t4_weather__p2"].to_numpy()
        multi_info = {"cohort": describe(multi), "binary_correlation": float(np.corrcoef(late, pred["hgb__t4_weather__p1"])[0, 1])}
    mlp_info = None
    if mlp_path.exists():
        mlp_pred = pd.read_parquet(mlp_path)
        assert_same(pred, mlp_pred, "MLP")
        prob = mlp_pred.set_index("flight_id").loc[pred.flight_id, "mlp__p1"].to_numpy()
        pred["mlp__p1"] = prob
        mlp_scores = scores(pred.y.to_numpy(), np.column_stack([1 - prob, prob]))
        summary = pd.concat([summary, pd.DataFrame([{"model": "mlp", **mlp_scores}])], ignore_index=True)
        monthly = []
        for month, group in pred.groupby("month_start"):
            p1 = group["mlp__p1"].to_numpy()
            monthly.append({"test_month": str(pd.Timestamp(month).date()), "model": "mlp",
                            **scores(group.y.to_numpy(), np.column_stack([1 - p1, p1]))})
        folds = pd.concat([folds, pd.DataFrame(monthly)], ignore_index=True)
        mlp_info = {"source": "results/mlp", "cohort": describe(mlp_pred),
                    "extra": json.loads((mlp_path.parent / "extra.json").read_text())}
    llm_info = llm(pred)
    llm_multi_info = llm(pd.read_parquet(multi_path), "multiclass") if multi_path.exists() else None
    if args.unified and (llm_info is None or llm_multi_info is None) and not args.allow_pending_llm:
        raise PipelineError("full-cohort LLM output is not complete; resume 08_llm_icl.py --all-test-flights first")
    models = summary["model"].tolist()
    months = sorted(pd.to_datetime(pred["month_start"]).dt.strftime("%Y-%m").unique())

    parts = {
        "summary_binary": records(summary),
        "summary_multiclass": multi_summary,
        "multiclass": multi_info,
        "mlp": mlp_info,
        "fold_metrics_binary": records(folds),
        "flights_binary": None if args.public else flights(pred, models),
        "explore_slices": explore_slices(pred, [m for m in models if "LEAKY" not in m]) if args.public else None,
        "selection": selection(),
        "pipeline": pipeline(),
        "llm": llm_info,
        "llm_multiclass": llm_multi_info,
    }
    parts["meta"] = {
        "cohort": cohort,
        "unified": args.unified,
        "public": args.public,
        "llm_status": "complete" if llm_info and llm_multi_info else "pending",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": commit(),
        "n_flights": len(pred),
        "late_rate": float(pred["y"].mean()),
        "test_months": [months[0], months[-1]],
        "n_months": len(months),
        "models": models,
        "available": {"binary": True, **{k: parts[k] is not None for k in ("summary_multiclass", "selection", "pipeline", "mlp", "llm", "llm_multiclass")}},
    }

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    for name, value in parts.items():
        if value is not None:
            (out / f"{name}.json").write_text(json.dumps(value, separators=(",", ":")))
        else:
            (out / f"{name}.json").unlink(missing_ok=True)
    if args.public:
        (out / "data.js").unlink(missing_ok=True)
        text = "".join(f.read_text() for f in out.glob("*.json"))
        if '"flight_id":' in text or str(PROJECT_ROOT) in text:
            raise PipelineError(f"public export in {out} contains flight IDs or local paths")
        size = sum(f.stat().st_size for f in out.glob("*.json")) / 1e6
        print(f"wrote public export {out} ({size:.2f} MB of aggregates, no per-flight data)")
        return
    (out / "data.js").write_text("window.DASHBOARD_DATA = " + json.dumps(parts, separators=(",", ":")) + ";\n")
    if args.unified:
        tracked = PROJECT_ROOT / "docs" / "modeling" / "CURRENT_RESULTS.json"
        snapshot = {"meta": parts["meta"], "selection": json.loads((RESULTS / "selection.json").read_text()),
                    "summary_binary": parts["summary_binary"], "summary_multiclass": multi_summary,
                    "mlp": mlp_info, "llm": llm_info, "llm_multiclass": llm_multi_info,
                    "data_manifest_sha256": json.loads(MANIFEST_PATH.read_text())["outputs_sha256"],
                    "environment": {"python": sys.version.split()[0],
                                    **{name: importlib.metadata.version(name) for name in ("numpy", "pandas", "scikit-learn", "polars", "pyarrow")}},
                    "source_sha256": {str(p.relative_to(PROJECT_ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                      for root in (PROJECT_ROOT / "src", PROJECT_ROOT / "scripts") for p in sorted(root.rglob("*.py"))}}
        tracked.write_text(json.dumps(snapshot, indent=2) + "\n")
    size = sum(f.stat().st_size for f in out.glob("*.json")) / 1e6
    print(f"wrote {out} ({len(pred)} flights, {size:.1f} MB of JSON, plus data.js)")


if __name__ == "__main__":
    run(main)
