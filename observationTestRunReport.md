# Observation report: first full local test run

**Run by:** Mark, 15 November 2026, with Claude assisting the investigation.
**Purpose:** run the whole pipeline (data → modelling → LLM extension) on a
team member's laptop for the first time, and record what happened, what went
wrong and why.
**Outcome:** the data pipeline ran as documented. The modelling stage ran but
was about ten times slower than it should have been, and the LLM report step
failed until the modelling outputs existed. Fixes are on branch
`feature/optimisation_workflow`, recorded as R20–R23 in
[revisionHistory.md](revisionHistory.md). **After the fixes, the full chain
(`04` → `05` → `09`) ran on this laptop in under 5 minutes of model fitting and
reproduced the documented selection and tier results** (see "Rerun after the
fixes").

## Environment

| Item | Value |
|---|---|
| Machine | MacBook Pro, Apple M5 Pro, 18 cores, 64 GB RAM, on AC power |
| OS / Python | macOS 27.2, Python 3.13.15 via `uv` |
| Code | branch `llm-icl` at `53cac7a` (data revision R11–R17, modelling, LLM extension) |
| Data | `pit_departures.parquet` for **2023-01 to 2025-12 only**, 127,319 rows (no 2026 data on this machine) |
| LLM | Ollama with `gemma4:26b` (25.8B parameters, Q4_K_M, 17 GB) pulled; no other Gemma models |

## Findings, in the order they came up

### O1. No Hugging Face setup is needed
- *Question:* is any Hugging Face account or token configuration needed before running?
- *Finding:* no. Nothing in the code or lockfile uses Hugging Face. The data
  sources (BTS, Iowa Mesonet, OurAirports) are public, and the LLM step uses
  Ollama's own model registry on `localhost:11434`. Ollama only has to be
  installed and running, with the models pulled.

### O2. Pushing a new branch needs an upstream once
- `git push` on a new local branch fails with "has no upstream branch". Run
  `git push --set-upstream origin <branch>` the first time, or set
  `git config --global push.autoSetupRemote true`.

### O3. `09_llm_results.py` failed: `results/binary/predictions.parquet` not found
- *Symptom:* `08_llm_icl.py --test` finished its LLM calls, then its report step
  (`09_llm_results.py`) raised `FileNotFoundError` on
  `results/binary/predictions.parquet`.
- *Cause:* not a path or naming bug. The report compares the LLM against the
  trained models' predictions, which `05_evaluate.py` writes, and `05` needs
  `results/selection.json` from `04_select.py`. Neither had been run on this
  machine. Teammates had run them, but `results/` is in `.gitignore`, so their
  outputs don't come with a `git pull`.
- *Contributing issue:* `08`'s preflight did check for the reference predictions,
  but only printed `WARN no reference predictions … the report needs them` and
  carried on. A full LLM run could take hours and only fail at the report step.
  (An earlier draft of this report said `08` didn't check at all; that was wrong.)
- *Resolution:* the README now lists every step in order and states that the LLM
  step needs `05` first. The LLM replies were already saved in
  `results/llm_test/raw.jsonl`, so only `09` needs rerunning. Since R24, `08`
  stops before any LLM call when the reference is missing (unless `--no-report`).

### O4. `04_select.py` was far slower than documented, with loud fans
- *Symptom:* after ~52 min, only 154 of 360 fits were done, with ~1,600–1,700%
  CPU (about 16 of 18 cores busy) and fans at full speed. Progress output went
  quiet for long stretches (joblib prints at increasing intervals).
- *Expected:* `MODELING_RESULTS.md` documents ~58 min **in total** on a 4-core
  cloud machine with `--jobs 2`. An 18-core laptop should be faster, not slower.
- *Not the cause:* Ollama. The loaded `gemma4:26b` model was idle (0.1% CPU),
  though it held ~8.6 GB of memory (see O7). macOS recorded no thermal or
  performance warnings, and memory was 56% free.
- *Estimate at the time:* another 1.5–2 h, mostly the three-class models. The
  run was stopped.

### O5. Root cause: the thread limit never reached the worker threads
The modelling scripts run fits in parallel threads (`joblib`, threading
backend) and tried to give each 2 threads with `threadpool_limits(2)` around
`Parallel(...)`. Gradient boosting uses OpenMP, and an OpenMP thread count is a
**per-thread** setting, so a limit set in the main thread doesn't reach the
workers. Measured:

| Where the gradient-boosting fit runs | OpenMP threads it uses |
|---|---|
| Main thread, inside `threadpool_limits(2)` | 2 |
| **joblib worker thread (where the fits actually ran)** | **18** |
| Worker thread with `OMP_NUM_THREADS=2` set | 2 |

So 4 workers × 18 threads competed for 18 cores: **151 threads** in the process.
The cores were busy, but largely with threads contending rather than fitting.
The same pattern was in `04_select.py`, `05_evaluate.py` and `07_analysis.py`.
Thread count affects only speed; the results were confirmed identical (O8).

### O6. Other workflow gaps in `04_select.py`
- **No resume:** results were written only at the very end, so stopping after
  50 minutes lost everything.
- **No `--task` option:** only the binary settings were needed to unblock
  `05 --task binary` and `09`, but the three-class search had to finish too.
- **Slowest jobs last:** jobs ran in list order, and the three-class models on
  the latest folds came last, so a run ends with a few long fits on a mostly
  idle machine.

### O7. Ollama setup notes
- `08_llm_icl.py` defaults to five models (`gemma4:e2b`, `e4b`, `12b`, `26b`,
  `31b`). Only `26b` was pulled, so runs need `--models gemma4:26b` or the
  preflight stops with "models not pulled".
- The script loads models with `keep_alive: -1`, so a model stays in memory
  (~8.6 GB for 26B) after the run until `ollama stop gemma4:26b`.

### O8. Local results will not match the documented numbers
This machine's table ends at 2025-12, so `05_evaluate.py` has **12 test months**
instead of the 20 (2025-01 to 2026-08) behind `MODELING_RESULTS.md`. Selection
(2024 only) is unaffected. Download and build through 2026-08 to reproduce the
documented results.

## Fixes made (branch `feature/optimisation_workflow`)

| # | Change | Files |
|---|---|---|
| 1 | Shared `run_parallel` helper applies the OpenMP limit inside each worker, and the BLAS limit around the run. Workers and threads are sized to the machine: one worker per usable core (container and cloud CPU limits respected), spare cores as threads when there are fewer jobs than cores. `--jobs` and `--threads-per-job` override it | `src/ml_model/parallel.py`; `scripts/04_select.py`, `05_evaluate.py`, `07_analysis.py` |
| 2 | Jobs start largest first (boosted trees, more classes, more training rows) | same |
| 3 | Every finished fit is appended to `results/selection_progress.jsonl`; a rerun resumes; `--fresh` starts over; records from a different feature table are ignored | `src/ml_model/checkpoint.py`, `scripts/04_select.py` |
| 4 | `04_select.py --task binary\|multiclass\|all`. A single-task run keeps the other task's earlier selection | `scripts/04_select.py` |

### Verification

| Check | Result |
|---|---|
| Unit tests | 77 pass, including new tests that the limit reaches worker threads, worker sizing for different machine shapes, largest-first order with results in input order, and checkpoint resume after an interrupted write |
| Splitting 18 cores, 30 fits (Nov–Dec 2024) | 18 workers × 1 thread **36 s** (1.9 GB peak), 9 × 2 39 s (1.3 GB), 6 × 3 47 s (1.1 GB), 3 × 6 63 s (0.8 GB): many fits run fastest at one thread each, and memory is not a constraint |
| Same 15 binary fits for Dec 2024, old behaviour imitated (4 workers × 18 threads) vs new default (9 × 2) | **202 s → 20 s**, 151 → ~100 OS threads; all 75 candidate scores **identical** (difference 0.0); same settings chosen |
| Full binary selection, 180 fits | **179 s** with the automatic plan (18 × 1); 211 s at a fixed 9 × 2. Before: the binary part alone took ~40 min. The settings chosen match `MODELING_RESULTS.md` round 2 |
| Ctrl+C after 30 s, then rerun | stopped with 17 of 180 fits saved and no `selection.json`; the rerun did the other 163 and chose the same settings as an uninterrupted run |

The three-class search was not timed after the fix.

## Rerun after the fixes (15 November, evening)

Mark reran the modelling and LLM steps on the same laptop, data and branch.

### `04_select.py --task binary`
- **Run time: 3.3 min** for all 180 fits. This run used R21's fixed default
  (9 workers × 2 threads); the automatic plan from R22 measured 179 s. Before
  the fix: 154 of 360 fits in 52 min.
- **Reproduces the documented selection:** learning rate 0.02, 31 leaves, minimum
  leaf 200, 300 trees, mean monthly log loss **0.3137**, identical to
  `MODELING_RESULTS.md` round 2. Logistic regression: C = 0.01 (0.3576).
- **The top settings are effectively tied.** The top 10 lie within 0.0007 log
  loss. Compared month by month, the winner beats the runner-up by 0.00018 ± 0.00039
  (8 of 12 months), which is indistinguishable. The `log_loss_sd` column (about
  0.053) mostly reflects how hard each month was (0.246 to 0.381) and is shared by
  every setting, so a month-by-month comparison is the right test.
- **Validation curve visible:** 100 trees at learning rate 0.02 underfit (about
  0.331); 1,000 large trees at 0.05 overfit (about 0.329); the best is in between.
- **Caveat for Xinran:** the winner sits on the grid edge for learning rate,
  leaves and minimum leaf, but the gaps are too small for a wider grid to matter.

### `05_evaluate.py --task binary`
- **Run time: 56 s** for 12 folds; the automatic plan chose 12 workers × 1 thread.
  The documented ~10 min on 4 vCPUs predates the fix.
- **Reproduces every documented conclusion.** Absolute AUCs are about 0.006
  lower because this machine's test set is 2025 only (O8):

| | This run (12 months) | `MODELING_RESULTS.md` (20 months) |
|---|---|---|
| Hour × carrier baseline, ROC-AUC | 0.700 | 0.708 |
| Boosted trees, t1–t4, ROC-AUC | **0.822** | **0.828** |
| Gain over baseline, 95% CI | [0.115, 0.130] | [0.115, 0.125] |
| Gain from each tier: t1 / t2 / t3 / t4 | +0.010 / +0.019 / +0.090 / +0.004 | +0.012 / +0.019 / +0.085 / +0.004 |
| Leaky control minus honest model | +0.061 | +0.061 |
| AUC before / after 09:00 | 0.638 / 0.829 | 0.647 / 0.836 |
| Month-to-month SD of AUC | 0.021 | — |

- The inbound tier carries the model, weather adds little once inbound status is
  known, and ignoring the cutoff would inflate AUC by 0.061.
- `05` created `mlflow.db`, browsable with
  `uv run mlflow ui --backend-store-uri sqlite:///mlflow.db`.

### `09_llm_results.py --test`
- **Succeeded.** This is the step that failed in O3; it now finds
  `results/binary/predictions.parquet`. Every setting returned **0% unparsed
  replies**, and the report, tables and four figures were written to
  `results/llm_test/`.
- **The accuracy figures are not meaningful:** `--test` scores only 6 flights
  (3 per month × 2 months), so the confidence intervals span roughly [0.26, 1.00].
  The trained models' perfect 1.000 is luck on 6 flights. The test checks the
  plumbing; real numbers need the full run.
- **Speed of `gemma4:26b` on this laptop, per prediction:** thinking off,
  0–64 examples, 0.4–1.5 s; 256 examples (~27,500-token prompt) 5.8 s; thinking
  budget 256 tokens 5–6 s; 1,024 tokens 16–19 s. Every thinking reply used its
  whole budget and needed the follow-up request ("forced 100%"), as the
  budget-forcing design expects.
- **Rough estimate for the full binary run on this laptop:** 2–3 hours for 26B
  over 12 test months (≈3,000 quick + ≈240 thinking predictions). This is an
  estimate; `08 --test` prints its own.

## Exception-handling audit (scripts 01–09)

Prompted by O3, every script was checked for how it fails. Expected failures
should stop with a one-line message naming the fix. Real bugs should keep their
traceback. Data gaps should never pass silently.

| Script | Before | After (R24) |
|---|---|---|
| 01 | Good: retries, per-file failure report, exit 1 on any failure, 130 on Ctrl+C | unchanged |
| 02 | A missing BTS month was skipped silently; an unreadable or wrong-shape file was skipped with a warning; a missing weather year gave null weather | Missing months, unreadable files, files from an older downloader (missing columns) and months with no weather match **stop the run** with the download command. Row-level failures still warn and drop (quarantine is phase 6) |
| 04 | Missing table or empty month range gave raw tracebacks | Clear messages; Ctrl+C reports how many fits are saved and how to resume |
| 05 | Missing `selection.json`, or no entry for the task, gave `FileNotFoundError` / `KeyError: 'multiclass'` | "run scripts/04_select.py --task multiclass" |
| 06 | Good: skips missing inputs with a hint | unchanged |
| 07 | Raw tracebacks; an `assert` as a data check; wrote a partial output before failing | All inputs checked before writing; the `assert` became an explicit error |
| 08 | Missing reference only warned; a failed report still exited 0; `--reference` was not passed on to `09` | Stops before LLM calls (unless `--no-report`); the report's exit status is passed on; `--reference` forwarded |
| 09 | Missing run or reference gave `FileNotFoundError` (O3), and empty folders were left behind | Clear messages before anything is created |

Mechanism: `src/utils/cli.py` (`PipelineError`, `require`, `run`). Verified
with 12 new tests and by triggering each failure on this machine: every one
exits with status 1 and a single line, e.g. `error: selection.json has no
'multiclass' settings: run scripts/04_select.py --task multiclass`. The normal
`02` run produced a table identical to the previous one.

## Open items
- **For Andrew (`08_llm_icl.py`):**
  - Review R24's changes to `08`/`09`: stop when the reference is missing, pass on the report's exit status, forward `--reference`.
  - Consider a finite `keep_alive` (e.g. `"30m"`) or unloading the model at the end.
  - `09_llm_results.py`'s report says timings are "wall-clock on the Mac Studio".
    That text is hard-coded; it should be generic, or name the machine actually used.
- **For Xinran:**
  - Review the threading changes in `04`, `05` and `07`.
  - Rerun `04`/`05` to refresh the timings in `MODELING_RESULTS.md`.
  - Optional: mention in the write-up that the top selection settings are statistically tied.
- **Data:** build through 2026-08 on machines meant to reproduce the reported results.
- **Not yet run on this laptop:** `04`/`05 --task multiclass`, `06_figures.py`,
  `07_analysis.py`, and the full (non-test) LLM run.
