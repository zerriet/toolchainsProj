# Is Your Flight Already Late?

**Predicting departure delays at Pittsburgh International Airport (PIT) two hours before take-off.**

Two hours before a scheduled PIT departure, can we predict whether the flight
will leave at least 15 minutes late, and how much do airport conditions, the
inbound aircraft and the weather add to the schedule alone? We built a
leakage-safe pipeline over U.S. Bureau of Transportation Statistics (BTS)
flight records, PIT weather reports (ASOS) and runway data from 2023-01 to
2026-08, compared trained models with a local LLM, and made every number
reproducible from the repository. It is aimed at travellers and airport or
airline operations staff. A course project for **06-763 Systems and Toolchains
for AI Engineers, Carnegie Mellon University** (Team 17).

**Live results dashboard:** https://ashy-smoke-0a5d3e200.3.azurestaticapps.net
(presentation deck at [`/presentation/`](https://ashy-smoke-0a5d3e200.3.azurestaticapps.net/presentation/))

## Key results

Held-out test period **2025-01 to 2026-08**: 20 monthly folds, **70,055
departures**, 18.0% of them 15+ minutes late. Settings were chosen on 2024 only.

| | ROC-AUC (late ≥ 15 min) |
|---|---|
| Hour × carrier baseline (timetable only) | 0.708 |
| Logistic regression, all tiers | 0.792 |
| Small neural network (MLP, 3 seeds), all tiers | 0.823 |
| **Gradient-boosted trees, all tiers** | **0.828** |
| Local LLM, Gemma 4 26B via Ollama (no training, no examples) | 0.733 (95% CI 0.727–0.739) |

- **Best model vs baseline:** boosted trees gain **+0.120 ROC-AUC** (95% day-bootstrap
  CI 0.114–0.125); PR-AUC rises from 0.323 to 0.648 and the Brier score falls from
  0.136 to 0.099.
- **What each feature group adds** (boosted trees, cumulative): schedule 0.720 →
  + PIT airport today 0.739 → **+ inbound aircraft 0.824** → + weather 0.828. A
  deliberately leaky control that uses post-cutoff information reaches 0.889, the
  size of the trap the two-hour cutoff avoids.
- **Trained models vs LLM:** on the same flights Gemma scores 0.733 for 15+ min
  and 0.712 for 60+ min delays, against 0.828 and 0.833 for boosted trees.
- **Reproducible:** `scripts/reproduce_results.py` refits every model from the
  clean data and recomputes the LLM results from the logged calls; all 84 reported
  numbers match.

Sources: [`docs/modeling/CURRENT_RESULTS.json`](docs/modeling/CURRENT_RESULTS.json)
(verified snapshot, also as [`CURRENT_RESULTS.md`](docs/modeling/CURRENT_RESULTS.md)),
[`docs/modeling/MODELING_RESULTS.md`](docs/modeling/MODELING_RESULTS.md) (method,
importance and error analysis), [`llm/README.md`](llm/README.md) (LLM calls and
results), [`revisionHistory.md`](revisionHistory.md) (R31–R32: verification and
reproduction).

## Pipeline

```mermaid
flowchart LR
    A[01_download<br/>BTS, ASOS, runways] --> B[02_prepare_data<br/>validated, leakage-safe<br/>feature table]
    B --> C[04_select<br/>settings on 2024]
    C --> D[05_evaluate<br/>20 monthly test folds]
    D --> E[06_figures]
    D --> F[07_analysis<br/>importance, errors]
    D --> M[08_mlp<br/>3-seed network]
    D --> G[08_llm_icl<br/>Gemma via Ollama]
    G --> H[09_llm_results]
```

Every feature uses only information published at least 10 minutes before the
cutoff (scheduled departure − 2 h). Evaluation uses rolling-origin monthly folds,
and every model is scored on the same flights, checked by flight-ID fingerprints.

**Tech stack:** Python 3.13 · uv · pytest · Polars · pandas · DuckDB · PyArrow /
Parquet · Pandera · scikit-learn · MLflow · Matplotlib · Ollama (Gemma 4) ·
Next.js/React and Astro (dashboard and deck) · Azure Static Web Apps.

## Quickstart

```bash
uv sync                                              # Python 3.13 + locked dependencies
uv run pytest -q                                     # 100 tests

# Build the data from public sources (~1.1 GB download), then train and evaluate
uv run python scripts/01_download.py --start 2023-01 --end 2026-08
uv run python scripts/02_prepare_data.py --start 2023-01 --end 2026-08
uv run python scripts/04_select.py
uv run python scripts/05_evaluate.py --task binary

uv run mlflow ui --backend-store-uri sqlite:///mlflow.db   # browse the logged runs
```

`data/` and the 250 MB LLM call log are not in Git. The course submission zip
ships them, and there `uv run python scripts/reproduce_results.py` regenerates
and checks every reported number (see [below](#for-graders-reproduce-our-numbers)).
The full run order is under [How to run](#how-to-run); the data pipeline is
described in [PIPELINE.md](PIPELINE.md).

## Team and roles

Course project for 06-763 at Carnegie Mellon University. As in the report's
work distribution:

| Team member | Led / worked on |
|---|---|
| Charlie Chan | Repository structure and shared Python environment; led the data download and preprocessing pipeline (flight, weather and runway records, validation, cleaning, the Parquet departure table) |
| Xinran Li | Led the machine-learning workstream: logistic regression, the neural network and gradient-boosted trees, and the feature-tier comparison |
| Andrew Liao | Led the LLM baseline: Gemma 4 prompts, in-context example selection, and comparison with the other models on the same test flights |
| Mark Tan | First validated data pipeline and its leakage rules; thread-oversubscription fix in hyperparameter search; final 20-month evaluation on one shared test cohort; public results dashboard |

All four contributed to the presentation and written report.

## Limitations and next steps

- **Single airport.** Only PIT departures were evaluated; other airports may need
  different features or calibration. Next: hold out whole airports to test transfer.
- **No real-time operations data.** Crew, maintenance and air-traffic-control
  information is not available at the cutoff, so departures before 09:00 (ROC-AUC
  0.647) and flights whose aircraft is already at PIT (0.626) are the hardest to
  rank. Next: test timestamped airline and ATC feeds.
- **Operations change over time.** Route and schedule changes can shift delay
  patterns; a deployed system should monitor monthly ROC-AUC and calibration and
  retrain on recent data.
- **Test months seen twice.** Test months were scored after both rounds of
  setting selection; the second round used 2024 alone and moved headline metrics
  by at most 0.003.

Sources: [`docs/modeling/MODELING_RESULTS.md`](docs/modeling/MODELING_RESULTS.md)
sections 2, 5 and 6; the written report, [`report/main.tex`](report/main.tex).

## Repository layout

| Path | Contents |
|---|---|
| `scripts/` | Numbered pipeline steps (01–12), `reproduce_results.py`, submission tooling |
| `src/` | Downloaders, data preparation, dataset loader, models, metrics, LLM prompting |
| `tests/` | pytest suite (timing rules, folds, cohort checks, exports) |
| `docs/` | Data dictionaries, modelling results and figures |
| `llm/` | Every logged Gemma call behind a reported number |
| `UI/`, `presentation/` | Results dashboard (Next.js) and presentation deck (Astro) |
| `report/` | Written report (LaTeX) and its figures |
| `legacy/` | The first, superseded pipeline, kept as the validation reference |
| `notebooks/` | Early data exploration |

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

## How to run

Run the steps **in order** from the repository root. Each step reads files the
previous one wrote. `data/`, `results/` and `mlflow.db` are not in Git, so
everyone regenerates them locally. No accounts or API keys are needed: the data
sources are public, and the LLM step runs on your own machine.

### 0. Setup

Install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync                 # Python 3.13 and the locked dependencies
uv run pytest -q        # 100 tests, about 10-30 s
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
