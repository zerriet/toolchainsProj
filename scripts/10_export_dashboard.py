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
  data.js                   all of the above in one script, for presentation/index.html
                            (loads from file:// without a server)
"""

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
        "date": pd.to_datetime(pred["FlightDate"]).dt.strftime("%Y-%m-%d").tolist(),
        "hour": pred["sched_hour_local"].astype(int).tolist(),
        "carrier": table["Reporting_Airline"].astype(str).tolist(),
        "dest": table["Dest"].astype(str).tolist(),
        "inbound": table["in_status"].astype(str).tolist(),
        "first_flight": table["first_flight_of_day"].astype(int).tolist(),
        "bad_weather": (table[WEATHER_FLAGS].fillna(0).sum(axis=1) > 0).astype(int).tolist(),
        "y": pred["y"].astype(int).tolist(),
        "delay": pred["dep_delay_minutes"].round(0).tolist(),
        # Four decimals keep ROC/PR-AUC within 0.0004 of summary.csv at a third of the size.
        "p": {m: np.round(pred[f"{m}__p1"].to_numpy(), 4).tolist() for m in models},
    }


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


def llm() -> dict | None:
    for name in ("llm", "llm_test"):
        folder = RESULTS / name
        if (folder / "binary" / "summary.csv").exists():
            summary = pd.read_csv(folder / "binary" / "summary.csv")
            config = json.loads((folder / "run_config.json").read_text())
            config.pop("test_rows", None)  # thousands of row ids, not needed
            return {"source": f"results/{name}", "test_run": bool(config.get("test", name == "llm_test")),
                    "summary": records(summary), "config": config}
    return None


def main() -> None:
    binary = RESULTS / "binary"
    require(binary / "predictions.parquet", "run scripts/05_evaluate.py --task binary")
    pred = pd.read_parquet(binary / "predictions.parquet")
    summary = pd.read_csv(binary / "summary.csv")
    folds = pd.read_csv(binary / "fold_metrics.csv")
    models = summary["model"].tolist()
    months = sorted(pd.to_datetime(pred["month_start"]).dt.strftime("%Y-%m").unique())

    parts = {
        "summary_binary": records(summary),
        "summary_multiclass": (records(pd.read_csv(RESULTS / "multiclass" / "summary.csv"))
                               if (RESULTS / "multiclass" / "summary.csv").exists() else None),
        "fold_metrics_binary": records(folds),
        "flights_binary": flights(pred, models),
        "selection": selection(),
        "pipeline": pipeline(),
        "llm": llm(),
    }
    parts["meta"] = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": commit(),
        "n_flights": len(pred),
        "late_rate": float(pred["y"].mean()),
        "test_months": [months[0], months[-1]],
        "n_months": len(months),
        "models": models,
        "available": {"binary": True, **{k: parts[k] is not None for k in ("summary_multiclass", "selection", "pipeline", "llm")}},
    }

    OUT.mkdir(parents=True, exist_ok=True)
    for name, value in parts.items():
        if value is not None:
            (OUT / f"{name}.json").write_text(json.dumps(value, separators=(",", ":")))
    (OUT / "data.js").write_text("window.DASHBOARD_DATA = " + json.dumps(parts, separators=(",", ":")) + ";\n")
    size = sum(f.stat().st_size for f in OUT.glob("*.json")) / 1e6
    print(f"wrote {OUT} ({len(pred)} flights, {size:.1f} MB of JSON, plus data.js)")


if __name__ == "__main__":
    main()
