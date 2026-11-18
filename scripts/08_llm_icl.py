"""In-context learning with local Gemma 4 models through Ollama.

  uv run python scripts/08_llm_icl.py --test   # checks + small run + full-run time estimate
  uv run python scripts/08_llm_icl.py          # full run, then 09_llm_results.py; resumable
  uv run python scripts/08_llm_icl.py --task multiclass   # under 15 / 15-59 / 60+ minutes

For each test month (same folds as 05_evaluate.py) we draw a fixed random set
of test flights and a nested, class-balanced example list from the three
months before it, using only rows whose labels were already known.

Phase 1: every model, thinking off, every number of examples.
Phase 2: thinking with a token budget, on a subset of flights and shots. Gemma 4
only switches thinking on or off, so the budget is enforced by capping output
tokens; if the model is cut off before answering, a follow-up request hands
back its reasoning so far and asks for the probability only ("budget forcing").

Phase 1 runs first so the main comparison is complete even if the --hours
deadline stops phase 2. Every reply is appended to results/llm/raw.jsonl
(results/llm_multiclass/ for --task multiclass), so a restart skips finished
predictions. Multiclass uses the same test flights, one third of each class in
the examples, and by default no thinking budgets.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.llm.icl import (MC_FORMAT, flight_row, nested_balanced, nested_stratified, parse_probabilities,
                         parse_probability, reference_probs, system_prompt, system_prompt_multiclass,
                         user_prompt, user_prompt_multiclass)
from src.ml_model.cohort import require_months, describe as describe_cohort
from src.ml_model.folds import load_table, monthly_folds
from src.ml_model.tasks import make_labels
from src.utils.constants import FEATURES_PATH, TARGET
from src.utils.cli import PipelineError

ROOT = Path(__file__).resolve().parents[1]
OLLAMA = "http://localhost:11434"
MODELS = "gemma4:e2b,gemma4:e4b,gemma4:12b,gemma4:26b,gemma4:31b"
EXAMPLE_MONTHS = 3
SEED = 0
FORCE_ANSWER = ("\n\nYour reasoning so far (cut off at the thinking budget):\n{thinking}\n\n"
                "Stop reasoning now. Reply with only the probability, a number between 0 and 1.")
FORCE_ANSWER_MC = ("\n\nYour reasoning so far (cut off at the thinking budget):\n{thinking}\n\n"
                   "Stop reasoning now. Reply with only the JSON object of the three class probabilities.")
DEFAULTS = {"binary": {"shots": "0,4,16,64,256", "think_budgets": "256,1024"},
            "multiclass": {"shots": "0,3,15,63,255", "think_budgets": ""}}


def ollama(path: str, body: dict | None = None, timeout: float = 1800) -> dict:
    req = urllib.request.Request(OLLAMA + path, json.dumps(body).encode() if body else None)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def chat(model, msgs, think: bool, num_predict: int, num_ctx: int, tries: int = 3, fmt=None) -> dict:
    body = {"model": model, "messages": msgs, "think": think, "stream": False, "keep_alive": -1,
            "options": {"temperature": 0, "num_ctx": num_ctx, "num_predict": num_predict}}
    if fmt:
        body["format"] = fmt
    for attempt in range(tries):
        try:
            return ollama("/api/chat", body)
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(30)


def can_think(model: str) -> bool:
    return "thinking" in ollama("/api/show", {"model": model}).get("capabilities", [])


def think_name(budget: int) -> str:
    return "off" if budget == 0 else str(budget)


def config_name(model: str, k: int, budget: int) -> str:
    """Model name in the 05_evaluate.py style: <model>__<setting>."""
    return f"{model.replace(':', '-').lower()}__k{k}_think-{think_name(budget)}"


def plan(df, folds, per_month: int | None, k_max: int, task: str) -> list[dict]:
    """Per test month: test rows, nested example rows and the training class rates.
    The test rows are the same for both tasks."""
    y = make_labels(df[TARGET].to_numpy(), task)
    months = []
    for f in folds:
        rng = np.random.default_rng([SEED, f.test_month.year, f.test_month.month])
        test = f.test_index.copy() if per_month is None else rng.permutation(f.test_index)[:per_month]
        recent = f.train_index[df.loc[f.train_index, "month_start"]
                               >= pd.Timestamp(f.test_month) - pd.DateOffset(months=EXAMPLE_MONTHS)]
        if task == "binary":
            base = float(y[f.train_index].mean())
            examples = nested_balanced(recent[y[recent] == 1], recent[y[recent] == 0], k_max, rng)
        else:
            base = np.bincount(y[f.train_index], minlength=3) / len(f.train_index)
            examples = nested_stratified([recent[y[recent] == c] for c in range(3)], k_max, rng)
        months.append({"month": str(f.test_month), "test": test, "base": base, "examples": examples})
    return months


def parse(reply: str, task: str) -> dict:
    """binary: p = P(late). multiclass: probs = [p0, p1, p2] and p = P(15+) = p1 + p2."""
    if task == "binary":
        return {"p": parse_probability(reply)}
    probs = parse_probabilities(reply)
    return {"probs": probs, "p": probs[1] + probs[2] if probs else float("nan")}


def predict(model, system, user, budget, num_ctx, task) -> dict:
    """One prediction; with a budget, force an answer if thinking ran out of tokens."""
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    answer_tokens = 16 if task == "binary" else 96
    fmt = None if task == "binary" else MC_FORMAT  # JSON schema; not with thinking, which it would cut off
    t0 = time.time()
    r = chat(model, msgs, budget > 0, budget + 32 if budget else answer_tokens, num_ctx,
             fmt=None if budget else fmt)
    reply, thinking = r["message"].get("content", ""), r["message"].get("thinking") or ""
    out = {**parse(reply, task), "forced": False, "thinking_chars": len(thinking),
           "prompt_tokens": r.get("prompt_eval_count", 0), "output_tokens": r.get("eval_count", 0),
           "done_reason": r.get("done_reason")}
    if budget and np.isnan(out["p"]):
        force = FORCE_ANSWER if task == "binary" else FORCE_ANSWER_MC
        msgs[1] = {"role": "user", "content": user + force.format(thinking=thinking)}
        r = chat(model, msgs, False, answer_tokens, num_ctx, fmt=fmt)
        reply = r["message"].get("content", "")
        out.update(**parse(reply, task), forced=True,
                   output_tokens=out["output_tokens"] + r.get("eval_count", 0))
    return {**out, "reply": reply[:200], "wall_s": time.time() - t0}


def run_task(df, y, m, model, budget, shots, n_flights, args, done, log, lock, deadline):
    """One worker job: one month, one thinking budget, every shot count (ascending,
    so each prompt extends the previous one and Ollama reuses the shared prefix)."""
    binary = args.task == "binary"
    system = system_prompt(m["base"]) if binary else system_prompt_multiclass(m["base"])
    make_user = user_prompt if binary else user_prompt_multiclass
    base = {"base_rate": m["base"]} if binary else {"base_rate": float(m["base"][1:].sum()),
                                                    "base_rates": m["base"].tolist()}
    n_flights = len(m["test"]) if args.all_test_flights else n_flights
    for k in shots:
        examples = [(flight_row(df.loc[i]), int(y[i])) for i in m["examples"][:k]]
        name = config_name(model, k, budget)
        for position, row in enumerate(m["test"][:n_flights], 1):
            if (name, int(row)) in done or time.time() > deadline:
                continue
            try:
                res = predict(model, system, make_user(examples, flight_row(df.loc[row])), budget,
                              args.num_ctx, args.task)
            except OSError as e:
                print(f"  WARN {name} row {row}: {e}; skipped (a rerun retries it)", flush=True)
                continue
            rec = {"flight_id": str(df.loc[row, "flight_id"]), "config": name, "model": model, "think": think_name(budget), "k": k,
                   "month": m["month"], "row": int(row), "y": int(y[row]), **base, **res}
            with lock:
                log.write(json.dumps(rec) + "\n")
                log.flush()
                if position % 100 == 0:
                    print(f"  {name} {m['month']}: {position}/{n_flights} flights", flush=True)


def preflight(models, args):
    print("== checks")
    if not FEATURES_PATH.is_file():
        sys.exit(f"missing {FEATURES_PATH}: run scripts/01_download.py and 02_prepare_data.py")
    try:
        have = {m["name"].lower(): m["name"] for m in ollama("/api/tags")["models"]}
    except OSError as e:
        sys.exit(f"Ollama server not reachable at {OLLAMA}: {e}")
    missing = [m for m in models if m.lower() not in have and f"{m.lower()}:latest" not in have]
    if missing:
        sys.exit(f"models not pulled: {missing}")
    models[:] = [have.get(m.lower()) or have[f"{m.lower()}:latest"] for m in models]  # server's spelling
    print(f"ok  feature table {FEATURES_PATH}")
    print(f"ok  ollama models {models}")
    df = load_table()
    if args.all_test_flights:
        require_months(df, args.first, args.last)
    folds = monthly_folds(df, args.first, args.last)
    print(f"ok  {len(df):,} rows; {len(folds)} test months {folds[0].test_month} .. {folds[-1].test_month}")
    # The report compares against 05_evaluate.py's predictions. Without them a
    # full run would spend hours on LLM calls and only fail at the report step.
    fix = f"run scripts/04_select.py --task {args.task}, then 05_evaluate.py --task {args.task}"
    problem = None
    if not args.reference.is_file():
        problem = f"no reference predictions at {args.reference}"
    else:
        try:
            reference = pd.read_parquet(args.reference)
            if args.all_test_flights:
                from src.ml_model.cohort import assert_same
                expected = df.loc[np.concatenate([f.test_index for f in folds])]
                assert_same(expected, reference, "LLM reference")
            reference_probs(df, folds, reference)
            print(f"ok  reference predictions line up: {args.reference}")
        except (ValueError, PipelineError) as e:
            problem = f"reference predictions do not match the feature table ({e})"
    if problem and not args.no_report:
        sys.exit(f"{problem}; the report needs them. {fix} (or pass --no-report)")
    if problem:
        print(f"WARN {problem}; --no-report is set, so the LLM run continues. {fix} before 09.")
    return df, folds


def estimate(records: pd.DataFrame, n_months: int, args) -> None:
    """Full-run hours per model from the test run: per-month prefix cost + per-flight cost."""
    print(f"\n== full-run estimate, one request at a time (--workers {args.workers} is usually "
          "~1.2-1.5x faster)")
    total = {"off": 0.0, "thinking": 0.0}
    for model, g in records.groupby("model", sort=False):
        hours = {"off": 0.0, "thinking": 0.0}
        for (think, k), c in g.groupby(["think", "k"]):
            c = c.sort_values("idx")
            first = c.groupby("month").head(1)["wall_s"].mean()
            rest = c.groupby("month")["wall_s"].apply(lambda s: s.iloc[1:]).mean()
            rest = first if np.isnan(rest) else rest
            n = args.total_test_flights / n_months if args.all_test_flights else (args.per_month if think == "off" else args.think_per_month)
            phase = "off" if think == "off" else "thinking"
            hours[phase] += n_months * (max(first - rest, 0) + n * rest) / 3600
        print(f"{model:14s} thinking off {hours['off']:5.2f} h   budgets {hours['thinking']:5.2f} h")
        for p in total:
            total[p] += hours[p]
    print(f"{'total':14s} thinking off {total['off']:5.2f} h   budgets {total['thinking']:5.2f} h   "
          f"= {sum(total.values()):.2f} h (deadline --hours {args.hours})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="checks, tiny run into results/llm_test, estimate")
    ap.add_argument("--task", choices=("binary", "multiclass"), default="binary")
    ap.add_argument("--models", default=MODELS)
    ap.add_argument("--shots", help="default binary 0,4,16,64,256; multiclass 0,3,15,63,255")
    ap.add_argument("--all-test-flights", action="store_true", help="evaluate every reference test flight, including all thinking configurations")
    ap.add_argument("--per-month", type=int, default=50, help="test flights per month, thinking off")
    ap.add_argument("--think-budgets", help="max thinking tokens to compare; default binary 256,1024, "
                    "multiclass none (pass '' for none)")
    ap.add_argument("--think-shots", default="0,16")
    ap.add_argument("--think-per-month", type=int, default=5, help="test flights per month, thinking")
    ap.add_argument("--hours", type=float, default=7.5, help="stop starting new predictions after this")
    ap.add_argument("--num-ctx", type=int, default=65536)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--first", default="2025-01")
    ap.add_argument("--last", default="2026-08")
    ap.add_argument("--reference", type=Path, help="default results/<task>/predictions.parquet")
    ap.add_argument("--no-report", action="store_true", help="skip 09_llm_results.py at the end")
    args = ap.parse_args()
    if args.test and args.all_test_flights:
        ap.error("--test and --all-test-flights are mutually exclusive; run a sampled smoke test separately")
    for key, value in DEFAULTS[args.task].items():
        if getattr(args, key) is None:
            setattr(args, key, value)
    args.reference = args.reference or ROOT / "results" / args.task / "predictions.parquet"
    args.shots = [int(s) for s in args.shots.split(",")]
    args.think_shots = [int(s) for s in args.think_shots.split(",")]
    args.think_budgets = [int(s) for s in args.think_budgets.split(",") if s]
    models = args.models.split(",")

    df, folds = preflight(models, args)
    y = make_labels(df[TARGET].to_numpy(), args.task)
    months = plan(df, folds, None if args.all_test_flights else args.per_month, max(args.shots), args.task)
    args.total_test_flights = sum(len(m["test"]) for m in months)
    out = ROOT / "results" / ("llm" + ("_multiclass" if args.task == "multiclass" else "")
                              + ("_test" if args.test else ""))
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "raw.jsonl"
    if args.test:
        raw.unlink(missing_ok=True)
        run_months, n_off, n_think, workers = months[:2], 3, 2, 1
    else:
        run_months, n_off, n_think, workers = months, args.per_month, args.think_per_month, args.workers
    cohort = describe_cohort(df.loc[np.concatenate([f.test_index for f in folds])])
    identity = {
        "cohort": cohort, "features_sha256": hashlib.file_digest(FEATURES_PATH.open("rb"), "sha256").hexdigest(),
        "task": args.task, "models": models,
        "model_digests": {m["name"]: m.get("digest") for m in ollama("/api/tags")["models"] if m["name"] in models},
        "shots": args.shots, "think_budgets": args.think_budgets,
        "think_shots": args.think_shots, "num_ctx": args.num_ctx, "all_test_flights": args.all_test_flights,
        "per_month": args.per_month, "think_per_month": args.think_per_month, "test": args.test,
        "prompt_sha256": hashlib.sha256((Path(__file__).read_bytes() + (ROOT / "src/llm/icl.py").read_bytes())).hexdigest(),
    }
    done = set()
    if raw.is_file() and not args.test:
        previous = json.loads((out / "run_config.json").read_text())
        if previous.get("run_identity") != identity:
            sys.exit(f"{out} belongs to another dataset or inference configuration; move it aside before starting this run")
    if raw.is_file():
        done = {(r["config"], r["row"]) for r in map(json.loads, raw.open())}
        print(f"resuming: {len(done)} predictions already in {raw}")
    (out / "run_config.json").write_text(json.dumps(
        {**{k: v for k, v in vars(args).items() if k != "reference"}, "models": models, "seed": SEED, "run_identity": identity, "cohort": cohort,
         "example_months": EXAMPLE_MONTHS, "n_off": n_off, "n_think": n_think,
         "months": [m["month"] for m in run_months],
         "test_rows": {m["month"]: m["test"].tolist() for m in run_months}}, indent=1))

    start, lock = time.time(), threading.Lock()
    deadline = start + args.hours * 3600
    thinkers = {m: can_think(m) for m in models}
    phases = [("thinking off", [(m, 0) for m in models]),
              ("thinking budgets", [(m, b) for m in models if thinkers[m] for b in args.think_budgets])]
    with raw.open("a") as log:
        for phase, runs in phases:
            if not runs:
                continue
            print(f"\n######## {phase}", flush=True)
            for model, budget in runs:
                shots, n = (args.shots, n_off) if budget == 0 else (args.think_shots, n_think)
                size = "all reference flights" if args.all_test_flights else f"{n} flights/month"
                print(f"== {model}, thinking {think_name(budget)}, shots {shots}, {size}", flush=True)
                with ThreadPoolExecutor(workers) as pool:
                    futures = [pool.submit(run_task, df, y, m, model, budget, shots, n, args, done, log,
                                           lock, deadline) for m in run_months]
                    for i, fut in enumerate(futures, 1):
                        fut.result()
                        print(f"  {i}/{len(futures)} months, {(time.time() - start) / 3600:.2f} h elapsed",
                              flush=True)
    if time.time() > deadline:
        print(f"\nDEADLINE: stopped after {args.hours} h; rerun the same command to finish the rest.")

    rec = pd.read_json(raw, lines=True)
    rec["idx"] = np.arange(len(rec))
    fails = rec.groupby("config")["p"].apply(lambda p: p.isna().mean())
    print(f"\nunparsed replies: {rec['p'].isna().mean():.1%} overall"
          + "".join(f"\n  {c}: {v:.0%}" for c, v in fails[fails > 0].items()))
    if rec["forced"].any():
        print(f"answers forced after the thinking budget ran out: "
              f"{rec.loc[rec['think'] != 'off', 'forced'].mean():.0%} of thinking replies")
    print(f"largest prompt: {rec['prompt_tokens'].max():,} tokens (num_ctx {args.num_ctx:,})")
    if args.test:
        print("\nsample replies:")
        for _, r in rec.groupby(["model", "think"]).head(1).iterrows():
            print(f"  {r['config']}: {r['reply']!r} -> {r['p']}{' (forced)' if r['forced'] else ''}")
        estimate(rec, len(months), args)
    if args.all_test_flights and not args.test:
        expected_rows = set(np.concatenate([m["test"] for m in run_months]).tolist())
        for model in models:
            for budget in [0, *args.think_budgets]:
                if budget and not thinkers[model]:
                    continue
                for k in (args.shots if budget == 0 else args.think_shots):
                    name = config_name(model, k, budget)
                    have = set(rec.loc[rec["config"] == name, "row"].tolist())
                    if have != expected_rows:
                        print(f"INCOMPLETE {name}: {len(have)}/{len(expected_rows)} flights; rerun the same command. No full-cohort report was published.")
                        return 2
    if not args.no_report:
        print("\n== building results (09_llm_results.py)", flush=True)
        report = subprocess.run([sys.executable, str(ROOT / "scripts" / "09_llm_results.py"),
                                 "--task", args.task, "--reference", str(args.reference),
                                 *(["--test"] if args.test else [])], check=False)
        if report.returncode:
            print(f"report failed (exit {report.returncode}); the LLM replies are saved, so rerun "
                  f"09_llm_results.py{' --test' if args.test else ''} --task {args.task} after fixing it",
                  file=sys.stderr)
        return report.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
