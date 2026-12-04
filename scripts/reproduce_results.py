"""Regenerate every number and figure in our talk and report, and check them.

  uv run python scripts/reproduce_results.py

Needs only data/clean/ and llm/ from the submission: no download, no API key,
no Ollama. Takes roughly 20-40 minutes on a laptop (the trained models are refit
for every test month).

Steps
  1. Check data/clean/pit_departures.parquet against the SHA-256 in its manifest.
  2. Refit the trained models: 2024 selection, monthly evaluation (binary and
     three-class), the three-seed MLP and the permutation/group analysis.
  3. Recompute the LLM results from llm/calls.jsonl with the same results script
     as the original run (09_llm_results.py), including day-bootstrap intervals,
     and the exploratory study's numbers from llm/exploratory/calls.jsonl.
  4. Compare every reported metric with docs/modeling/CURRENT_RESULTS.json.
  5. Rebuild the figures and the dashboard data.

Exit code 0 means every number matched (tolerance 0.002, below the three
decimals we report). Logs: results/reproduce/.
"""

import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "results" / "reproduce"
TOLERANCE = 0.002
PY = [sys.executable, "-u"]


def step(name: str, args: list[str]) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    print(f"[{time.strftime('%H:%M:%S')}] {name} ...", flush=True)
    with (LOGS / f"{name}.log").open("w") as log:
        code = subprocess.call(PY + args, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    if code:
        sys.exit(f"{name} failed (exit {code}); see {LOGS / (name + '.log')}")
    print(f"           done in {time.time() - t0:.0f} s", flush=True)


def check_clean_data() -> None:
    manifest = json.loads((ROOT / "data/clean/manifest.json").read_text())
    actual = hashlib.sha256((ROOT / "data/clean/pit_departures.parquet").read_bytes()).hexdigest()
    recorded = [h for path, h in manifest["outputs_sha256"].items() if path.endswith("pit_departures.parquet")]
    if actual not in recorded:
        sys.exit("data/clean/pit_departures.parquet does not match its manifest SHA-256")
    print(f"data/clean/pit_departures.parquet SHA-256 ok ({actual[:16]}...)")


def rebuild_llm_runs() -> None:
    """Write 09_llm_results.py's inputs (raw replies + run config) from llm/."""
    folders = {"binary": ROOT / "results/llm", "multiclass": ROOT / "results/llm_multiclass"}
    for folder in folders.values():
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
    handles = {task: (folders[task] / "raw.jsonl").open("w") for task in folders}
    with (ROOT / "llm/calls.jsonl").open() as calls:
        for line in calls:
            c = json.loads(line)
            rec = {"flight_id": c["flight_id"], "config": c["config"], "model": c["model"], "think": "off",
                   "k": 0, "month": c["month_start"], "row": c["table_row"], "y": c["label"],
                   "p": c["parsed"]["p_late15"], "forced": False, "thinking_chars": 0,
                   "prompt_tokens": c["prompt_tokens"], "output_tokens": c["output_tokens"],
                   "done_reason": c["done_reason"], "reply": c["raw_response"], "wall_s": c["wall_s"]}
            if c["task"] == "binary":
                rec["base_rate"] = c["base_rate"]
            else:
                rec["base_rates"], rec["probs"] = c["base_rates"], c["parsed"]["probs"]
                rec["base_rate"] = sum(c["base_rates"][1:])
            handles[c["task"]].write(json.dumps(rec) + "\n")
    for task, handle in handles.items():
        handle.close()
        shutil.copy(ROOT / f"llm/run_config_{task}.json", folders[task] / "run_config.json")
    print("rebuilt results/llm*/raw.jsonl from llm/calls.jsonl")


def compare(reference: dict) -> list[str]:
    """Every reported metric vs the tracked snapshot; returns the mismatches."""
    checks = []
    binary = pd.read_csv(ROOT / "results/binary/summary.csv").set_index("model")
    for row in reference["summary_binary"]:
        if row["model"] == "mlp":
            continue
        for metric in ("roc_auc", "pr_auc", "brier", "log_loss"):
            checks.append((f"binary {row['model']} {metric}", row[metric], binary.loc[row["model"], metric]))
    multi = pd.read_csv(ROOT / "results/multiclass/summary.csv").set_index("model")
    for row in reference["summary_multiclass"]:
        for metric in ("roc_auc_late15", "roc_auc_60+", "pr_auc_60+"):
            if metric in row and row.get(metric) is not None:
                checks.append((f"3-class {row['model']} {metric}", row[metric], multi.loc[row["model"], metric]))
    mlp = pd.read_csv(ROOT / "results/mlp/summary.csv")
    mlp_row = mlp[mlp["model"].str.contains("average")].iloc[0]
    ref_mlp = next(r for r in reference["summary_binary"] if r["model"] == "mlp")
    checks.append(("MLP (3 seeds) roc_auc", ref_mlp["roc_auc"], mlp_row["roc_auc"]))
    for key, task, metric in (("llm", "binary", "roc_auc"), ("llm_multiclass", "multiclass", "roc_auc_60+")):
        folder = "llm" if task == "binary" else "llm_multiclass"
        got = pd.read_csv(ROOT / f"results/{folder}/{task}/summary.csv").set_index("model")
        for row in reference[key]["summary"]:
            if not str(row["model"]).startswith("gemma"):
                continue
            for m in (metric, f"{metric}_lo", f"{metric}_hi"):
                checks.append((f"Gemma {task} {m}", row[m], got.loc[row["model"], m]))
    checks += exploratory_checks()
    failures = []
    print(f"\n{'check':<48}{'reported':>10}{'reproduced':>12}")
    for name, want, got in checks:
        ok = abs(float(want) - float(got)) <= TOLERANCE
        print(f"{name:<48}{float(want):>10.4f}{float(got):>12.4f}  {'ok' if ok else 'MISMATCH'}")
        if not ok:
            failures.append(name)
    return failures


# Andrew Liao's exploratory study (llm/exploratory/), as quoted in the report and talk.
EXPLORATORY = {"Gemma 26B, no examples (1,000 flights)": ("gemma4-26b__k0_think-off", None, 0.785),
               "  95% CI low": ("gemma4-26b__k0_think-off", "lo", 0.751),
               "  95% CI high": ("gemma4-26b__k0_think-off", "hi", 0.820),
               "Gemma 26B, thinking 1,024 (100 flights)": ("gemma4-26b__k0_think-1024", None, 0.792),
               "Gemma 26B, thinking off (same 100 flights)": ("gemma4-26b__k0_think-off@100", None, 0.709)}
SAMPLE_REFS = {"hgb__t4_weather": 0.866, "lr__t4_weather": 0.821, "baseline": 0.739}


def exploratory_checks() -> list[tuple[str, float, float]]:
    """Recompute the exploratory numbers from llm/exploratory/calls.jsonl (no Ollama)."""
    import importlib.util
    import numpy as np
    from sklearn.metrics import roc_auc_score

    spec = importlib.util.spec_from_file_location("llm09", ROOT / "scripts/09_llm_results.py")
    llm09 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(llm09)
    calls = pd.read_json(ROOT / "llm/exploratory/calls.jsonl", lines=True)
    calls["p"] = calls["parsed"].map(lambda d: d["p_late15"]).astype(float).fillna(calls["base_rate"])
    ref = pd.read_parquet(ROOT / "results/binary/predictions.parquet")
    think_rows = set(calls.loc[calls["config"] == "gemma4-26b__k0_think-1024", "table_row"])
    checks = []
    for name, (config, part, want) in EXPLORATORY.items():
        subset = config.endswith("@100")
        g = calls[calls["config"] == config.removesuffix("@100")]
        if subset:
            g = g[g["table_row"].isin(think_rows)]
        y, p = g["label"].to_numpy(), g["p"].to_numpy()
        if part is None:
            got = roc_auc_score(y, p)
        else:
            days = ref.loc[g["table_row"], "FlightDate"].astype(str).to_numpy()
            got = llm09.day_ci(days, y, np.column_stack([1 - p, p]), "roc_auc", 300)[0 if part == "lo" else 1]
        checks.append((f"exploratory {name}", want, got))
    rows = calls.loc[calls["config"] == "gemma4-26b__k0_think-off", "table_row"].to_numpy()
    y = calls.loc[calls["config"] == "gemma4-26b__k0_think-off", "label"].to_numpy()
    for model, want in SAMPLE_REFS.items():
        checks.append((f"exploratory sample {model}", want, roc_auc_score(y, ref.loc[rows, f"{model}__p1"])))
    return checks


def main() -> None:
    reference = json.loads((ROOT / "docs/modeling/CURRENT_RESULTS.json").read_text())
    LOGS.mkdir(parents=True, exist_ok=True)
    (LOGS / "reference_CURRENT_RESULTS.json").write_text(json.dumps(reference, indent=2))
    check_clean_data()
    step("04_select", ["scripts/04_select.py", "--task", "all", "--fresh"])
    step("05_evaluate_binary", ["scripts/05_evaluate.py", "--task", "binary", "--first", "2025-01", "--last", "2026-08"])
    step("05_evaluate_multiclass", ["scripts/05_evaluate.py", "--task", "multiclass", "--first", "2025-01", "--last", "2026-08"])
    step("08_mlp", ["scripts/08_mlp.py", "--first", "2025-01", "--last", "2026-08"])
    step("07_analysis", ["scripts/07_analysis.py"])
    rebuild_llm_runs()
    step("09_llm_binary", ["scripts/09_llm_results.py", "--task", "binary"])
    step("09_llm_multiclass", ["scripts/09_llm_results.py", "--task", "multiclass"])
    failures = compare(reference)
    step("06_figures", ["scripts/06_figures.py"])
    step("10_export", ["scripts/10_export_dashboard.py", "--unified"])
    # 10_export rewrites the tracked snapshot; keep the reproduced copy for
    # inspection and restore the original record (it holds the verification log).
    snapshot = ROOT / "docs/modeling/CURRENT_RESULTS.json"
    shutil.copy(snapshot, LOGS / "CURRENT_RESULTS.reproduced.json")
    snapshot.write_text(json.dumps(reference, indent=2) + "\n")
    step("report_figures", ["report/make_figures.py"])
    if failures:
        sys.exit(f"\n{len(failures)} number(s) differ from the report by more than {TOLERANCE}: {failures}")
    print("\nAll reported numbers reproduced. Figures: docs/modeling/figures/, report/figures/; "
          "dashboard data: UI/public/data/.")


if __name__ == "__main__":
    main()
