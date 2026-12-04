# FlightDelayPredictor

## Is Your Flight Already Late?

Team 17's final project for **06-763 Systems and Toolchains for AI Engineers**.  
We ask: **two hours before a scheduled departure from Pittsburgh (PIT), can we predict whether the flight will depart at least 15 minutes late, and how much do airport conditions, inbound aircraft, and weather improve on the schedule alone?** The intended users are travelers and airport or airline operations staff.

## For graders: reproduce our numbers

No API key, account or download is needed. The submission includes the data
the models were trained on (`data/clean/`) and every LLM call behind a reported
number (`llm/calls.jsonl`). Run from the folder that contains this README:

```sh
# 1. Environment (Python 3.13, exact versions from uv.lock)
curl -LsSf https://astral.sh/uv/install.sh | sh     # only if uv is not installed
uv sync --frozen

# 2. Regenerate every number and figure in the talk and report, and check them
#    (about 20-40 min on a laptop; no Ollama needed)
uv run python scripts/reproduce_results.py
```

`reproduce_results.py` verifies `data/clean/` against its SHA-256, refits all
trained models (2024 selection, 20 monthly test folds, three-seed MLP,
permutation and group analysis), recomputes the Gemma results from
`llm/calls.jsonl`, and prints every reported metric next to the value in
[`docs/modeling/CURRENT_RESULTS.json`](docs/modeling/CURRENT_RESULTS.json). It
exits non-zero if any differs by more than 0.002. Figures are written to
`docs/modeling/figures/` and `report/figures/`; logs to `results/reproduce/`.

**Raw data (optional, 1.1 GB).** The BTS flight files exceed the size limit, so
they are not in the zip. Download and verify them, then rebuild `data/clean/`:

```sh
uv run python scripts/01_download.py                 # BTS 2023-01..2026-08, ASOS, runways
(cd data/raw && shasum -a 256 -c SHA256SUMS)         # all 49 files must print OK
uv run python scripts/02_prepare_data.py --start 2023-01 --end 2026-08
```

The ASOS weather and runway files are included as received in `data/raw/`; a
fresh BTS download is byte-identical to ours (checked on 2023-01).

**LLM inference (optional, about 21 hours).** The reported Gemma numbers are
recomputed from the logged calls above. To re-run inference itself, install
[Ollama](https://ollama.com), `ollama pull gemma4:26b` (our digest is in
[`llm/README.md`](llm/README.md)), then run the `llm-binary` and
`llm-multiclass` stages of `scripts/11_sync_results.py`.

| Path | Contents |
|---|---|
| `data/raw/` | ASOS + runways as received, `SHA256SUMS` for all raw files incl. BTS |
| `data/clean/` | `pit_departures.parquet` (154,827 departures, the model input), manifest, row counts |
| `llm/` | `calls.jsonl` (140,110 full-cohort calls) and `exploratory/` (20,981 calls of the earlier sampled study); view any prompt with `uv run python scripts/show_llm_prompt.py <call_id>`; see [`llm/README.md`](llm/README.md) |
| `docs/modeling/CURRENT_RESULTS.json` | Every reported number with cohort and code fingerprints |
| `report/`, `presentation/`, `UI/` | Written report, presentation deck, results dashboard |

## Team and responsibilities

As in the report's work distribution:

| Team member | Led / worked on |
|---|---|
| Charlie Chan | Repository structure and shared Python environment; led the data download and preprocessing pipeline (flight, weather and runway records, validation, cleaning, the Parquet departure table) |
| Xinran Li | Led the machine-learning workstream: logistic regression, the neural network and gradient-boosted trees, and the feature-tier comparison |
| Andrew Liao | Led the LLM baseline: Gemma 4 prompts, in-context example selection, and comparison with the other models on the same test flights |
| Mark Tan | First validated data pipeline and its leakage rules; thread-oversubscription fix in hyperparameter search; final 20-month evaluation on one shared test cohort; public results dashboard |

All four contributed to the presentation and written report.

## How to run

Run the steps **in order** from the repository root. Each step reads files the
previous one wrote. `data/`, `results/` and `mlflow.db` are not in Git, so
everyone regenerates them locally. No accounts or API keys are needed: the data
sources are public, and the LLM step runs on your own machine.

### 0. Setup

Install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync                 # Python 3.13 and the locked dependencies
uv run pytest -q        # 89 tests, about 10 s
```

### 1. Data pipeline (scripts 01–02)

Details: [PIPELINE.md](./PIPELINE.md).

```bash
uv run python scripts/01_download.py --start 2023-01 --end 2026-08      # BTS flights, PIT weather, runways
uv run python scripts/02_prepare_data.py --start 2023-01 --end 2026-08  # -> data/clean/pit_departures.parquet
```

### 2. Modelling (scripts 04–07)

Details and results: [docs/modeling/MODELING_RESULTS.md](./docs/modeling/MODELING_RESULTS.md).

```bash
uv run python scripts/04_select.py                      # settings chosen on 2024 -> results/selection.json
uv run python scripts/05_evaluate.py --task binary      # -> results/binary/predictions.parquet, MLflow runs
uv run python scripts/05_evaluate.py --task multiclass  # -> results/multiclass/
uv run python scripts/06_figures.py                     # -> results/figures/ (needs both 05 runs)
uv run python scripts/07_analysis.py                    # -> results/analysis/ (needs both 05 runs)
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db  # browse the logged runs
```

Parallel fits size themselves to the machine: one worker per usable core while
there are more fits than cores, with spare cores given to each fit as threads
when there are fewer. "Usable" respects container and cloud CPU limits. The plan
is printed at the start, e.g. `180 jobs on 18 usable cores: 18 workers x 1 thread
each`. Use `--jobs N` (and optionally `--threads-per-job`) to override it, for
example a smaller number for a quieter laptop.
`04_select.py --task binary` selects only the binary settings. Stopping
`04_select.py` with Ctrl+C keeps finished fits, and the next run resumes (add
`--fresh` to start over).

### 3. LLM extension (scripts 08–09, optional)

Local Gemma 4 models through [Ollama](https://ollama.com), compared with the
trained models on the same test flights. Decisions and results:
[revisionHistory.md](./revisionHistory.md), R18 and R19. **It needs step 2's
`05_evaluate.py` output for the same task first**, because the report compares
against those predictions.

```bash
# Install and start Ollama (the desktop app runs the server), then pull models.
ollama pull gemma4:26b                     # the defaults also use e2b, e4b, 12b and 31b

uv run python scripts/08_llm_icl.py --test --models gemma4:26b   # checks, a small run, a time estimate
uv run python scripts/08_llm_icl.py --models gemma4:26b          # binary; resumable -> results/llm/RESULTS.md
uv run python scripts/08_llm_icl.py --task multiclass --models gemma4:26b  # needs 05 --task multiclass
uv run python scripts/09_llm_results.py --test                   # rebuild a report without new LLM calls

ollama stop gemma4:26b                     # free the model's memory afterwards
```

Leave out `--models` to run every default model (all five must be pulled). The
larger models need tens of GB of disk and memory.

### Run order at a glance

```
01_download → 02_prepare_data → 04_select → 05_evaluate (binary, multiclass) → 06_figures, 07_analysis
                                                       └──────────────→ 08_llm_icl → 09_llm_results
```

Observations from the first full local run, and the fixes they led to, are in
[observationTestRunReport.md](./observationTestRunReport.md).

### One synchronized evaluation cohort (2025-01 through 2026-08)

To avoid mixing local 12-month runs, historical report values and sampled LLM
results, the synchronized workflow checks exact flight identities and observed
outcomes across binary, multiclass, the three-seed MLP and both LLM tasks:

```bash
uv run python scripts/11_sync_results.py
# Resume the same run after an interruption; completed stages are recorded.
uv run python scripts/11_sync_results.py --resume
```

This downloads/prepares the complete input range, selects settings on 2024 only,
evaluates 20 test months, and runs the installed `gemma4:26b` model with **zero
examples, thinking off, on every test flight** for each task. It does not search
LLM settings on the test cohort. Both LLM runs can take many hours; replies are
saved per flight, and resume rejects a changed dataset, prompt, model digest or
inference configuration. Keep Ollama running and the computer awake.

Progress and logs are in `results/synchronized/status.json` and
`results/synchronized/*.log`. Sampled legacy LLM outputs are archived before a
new full-cohort run. The trained-model export marks LLM results pending until
they finish; historical/sample figures are not substituted. The final stage
runs `scripts/12_verify_results.py` and writes the verified tracked summaries to
`docs/modeling/CURRENT_RESULTS.json` and `CURRENT_RESULTS.md`. Raw data and
per-flight predictions remain ignored by Git. Do not describe a pending run as
complete or manually edit the generated scores.

For a manual final refresh after all inference completes:

```bash
uv run python scripts/10_export_dashboard.py --unified
uv run python scripts/12_verify_results.py
```

Exports preserve probability precision; existing metric-test tolerances are
unchanged. A missing month, different flight ID/outcome, partial MLP/LLM result,
or subset comparison blocks publication rather than silently changing samples.
