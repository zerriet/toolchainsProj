# Is Your Flight Already Late?

Team 17's final project for **06-763 Systems and Toolchains for AI Engineers**.
We ask: **two hours before a scheduled departure from Pittsburgh International
Airport (PIT), can we predict whether the flight will depart at least 15 minutes
late, and how much do airport conditions, inbound aircraft, and weather improve
on the schedule alone?** The intended users are travelers and airport or airline
operations staff.

**Current status:** two pipelines live in this repository.

- `src/toolchainproj/` is the January 2025 prototype. It covers download, normalization, Parquet,
  DuckDB queries, and 21 unit tests.
- `src/pit_model/` and `scripts/` are the full study. It covers all 36 months of 2023–2025, KPIT
  weather, inbound-aircraft features, pandera checks, the baseline, logistic regression, and
  gradient-boosted trees under rolling-origin evaluation, plus a 20-flight hand-check.

Both reproduce the proposal's January 2025 counts exactly. Results are in
[Full study: results](#results).

## Team and responsibilities

Responsibilities below follow the project proposal; update them if the team
changes ownership.

| Workstream | Team members |
|---|---|
| Data pipeline | Charlie Chan and Mark |
| Modelling | Andrew Liao and Xinran Li |
| Presentation and written report | Whole team |

## Proposed study

The target is the probability that `DepDel15 == 1` for **non-cancelled PIT
departures**. Both zero and one are valid labels. Cancelled flights are excluded
from the target population but retained separately for analysis and potential
airport-condition features.

| Component | Proposal |
|---|---|
| Flight data | [BTS Reporting Carrier On-Time Performance](https://transtats.bts.gov/PREZIP/), monthly files for 2023–2025 |
| Weather data | NOAA ASOS observations for KPIT through the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/request/download.phtml) |
| Baseline | Delay rate by scheduled hour and carrier, estimated from training data |
| Models | Logistic regression and scikit-learn `HistGradientBoostingClassifier` |
| Feature tiers | Schedule; then PIT conditions that day; then inbound-aircraft information; then weather |
| Information cutoff | Every predictive feature must be available before scheduled departure minus two hours, T−2h |
| Evaluation | Expanding monthly rolling-origin splits: train from 2023 through month k, test month k+1, over 2024–2025; no shuffled split |
| Reporting | ROC-AUC, PR-AUC, Brier score, reliability diagrams, monthly variation, and results before/after 09:00 PIT local time |
| Experiments | MLflow runs by feature tier, with model and fold identified, recording configuration, seed, code version, and data version |

The proposal also calls for an explicitly leaky comparison and bootstrap
intervals when assessing small improvements. The original proposal has no LLM
component; two optional extensions are recorded below for team consideration.

## Full study (`src/pit_model/`, `scripts/`)

### Reproduce every number

Use Python 3.13 or later and [uv](https://docs.astral.sh/uv/). Run the commands from the repository
root. No API keys are needed.

```bash
uv sync --locked
uv run python scripts/download.py            # ~1 GB raw data -> data/raw/, verified against SHA256SUMS
uv run python src/pit_model/pipeline.py      # -> data/clean/pit_departures.parquet, results/counts.csv
uv run python src/pit_model/evaluate.py      # -> results/metrics_*.csv, predictions.parquet, reliability.png
uv run python scripts/hand_check.py          # -> results/hand_check.md (20 flights recomputed from raw)
```

- `download.py` skips files that are already present and match `SHA256SUMS`.
- `pipeline.py` stops on any pandera check failure.
- `evaluate.py --folds 3 --n-boot 20` gives a quick check on the first three test months.

MLflow runs are logged to `mlflow.db`. To browse them:
`uv run mlflow ui --backend-store-uri sqlite:///mlflow.db`.
`results/`, `data/`, and `mlflow.db` are Git-ignored; the commands above regenerate them.

The repo was checked from a fresh branch. `counts.csv` is byte-identical to the original run, the first
three folds match to 1e-12, all 20 hand-check flights match, and the 21 prototype tests pass.

### Data

| Source | What | License | Raw files |
|---|---|---|---|
| BTS On-Time Reporting (Reporting Carrier) | every US domestic flight, 2023–2025 | public domain | `data/raw/bts/bts_YYYY_MM.zip` (36) |
| NOAA ASOS KPIT via Iowa Environmental Mesonet | METAR + specials, UTC | public domain | `data/raw/asos/kpit_YYYY.csv` (3) |
| `airportsdata` package (+ 1 hand entry, PBI) | airport → IANA time zone | MIT | via `uv.lock` |

IEM serves weather from a live database. If IEM re-processes a year, its checksum will change.
The BTS files are static.

Each step's row count goes to `results/counts.csv`. The main numbers:

| Step | Rows |
|---|---:|
| Flights nationwide, 36 monthly files | 20,928,579 |
| Legs touching PIT (departures + arrivals) | 258,269 |
| Duplicates; DST-skipped or repeated local times | 0; 0 |
| Legs with an impossible scheduled block time (caught by pandera, dropped) | 2 |
| PIT departures | 129,136 |
| Canceled, excluded from target (69 of them still carry a delay label) | 1,818 |
| **Operated PIT departures in the modeling table** | **127,318** |
| No inbound leg within 12 h / first flight of the day | 9,950 / 42,967 |
| KPIT reports (1 duplicate timestamp removed) | 30,863 |
| Blank gust filled as "no gust" / blank ceiling filled as "unlimited" (12,000 ft) | 25,942 / 20,743 |
| Departures with no KPIT report in the 3 h before the cutoff | 0 |

### Key decisions

- **Target:** `DepDel15` for PIT departures that operated. Canceled flights are excluded by
  `Cancelled == 1`, not by a missing label, because 69 canceled flights still carry a label.
- **Time:** BTS times are local at each airport and ASOS times are UTC, so every time is converted to
  UTC using each airport's own time zone. Actual times are computed as scheduled time + signed delay,
  which avoids `hhmm` midnight wrap. When the scheduled arrival clock time is earlier than departure,
  the flight is treated as landing the next day. Local times skipped (spring) or repeated (fall) by DST
  are counted and dropped, never guessed.
- **Cutoff C = scheduled departure − 2 h.** A feature may use only information timestamped before C.
  Pandera stops the pipeline if an inbound or weather timestamp is not before C.

| Tier | Features | Rule at C |
|---|---|---|
| 1 Schedule | scheduled hour, carrier, weekday, month, destination, distance, first flight of day | Known weeks ahead. "First flight" = no inbound of this tail landing at PIT earlier the same PIT local date |
| 2 PIT today | earlier departures scheduled before C: count, count gone, mean delay and late share of those gone, count still waiting | A delay counts only if the flight actually left before C. A canceled flight counts as "waiting" |
| 3 Inbound aircraft | status, known delay, scheduled turn time | Same tail's latest PIT arrival within 12 h. `arrived` (arrival delay), `airborne` (departure delay), `late_to_leave` (lower bound C − scheduled departure), `not_due`, `none` |
| 4 Weather | last KPIT report strictly before C, ≤ 3 h old | Blank gust = sustained wind; blank ceiling = 12,000 ft; flagged `*_filled`. Other nulls stay null |
| Leaky (comparison only) | whole-day PIT late rate, inbound final arrival delay, cancellation count, inbound canceled | Ignores C on purpose, to size what a careless pipeline would report |

- **Cancellations:** BTS has no cancellation timestamp, so we cannot know whether a cancellation was
  public at C. A canceled flight is treated as one that has not left, and a canceled inbound is judged
  by its schedule only. Cancellation counts appear only in the leaky set. This matches the prototype's
  treatment of `retrospective_same_day_prior_cancellations`.

### Experiments

- **Split:** rolling origin by month. Fold k trains on every month before test month k; the test months
  are 2024-01 … 2025-12, giving 24 folds and 85,753 test flights (16.7% late). Never shuffled.
- **Baseline:** the training-period delay rate for each (scheduled hour, carrier) cell. If a cell is
  empty it falls back to the carrier rate, then the overall rate.
- **Models:**
  - Logistic regression: one-hot for categoricals (min frequency 20); median imputation with a
    missing indicator and standardization for numerics.
  - `HistGradientBoostingClassifier`: lr 0.05, 300 iterations, 31 leaves, min 50 samples per leaf,
    L2 1.0, native categoricals, seed 0.
  - All preprocessing is fit on the training fold only.
- **Feature sets are cumulative:** t1, t1–t2, t1–t3, t1–t4, then t1–t4 plus the leaky features.
  Every set is run for both models, giving 10 models plus the baseline per fold.
- **Metrics:**
  - ROC-AUC, PR-AUC, and Brier score, pooled over test months and per fold.
  - The same metrics split before and after 09:00 PIT time.
  - A 95% day-level bootstrap (300 resamples) of the model − baseline difference.
  - A reliability diagram.

### Results

Pooled over 24 test months (85,753 flights):

| Model, features | ROC-AUC | PR-AUC | Brier | ΔAUC vs baseline (95% day bootstrap) |
|---|---:|---:|---:|---|
| Baseline (hour × carrier) | 0.704 | 0.295 | 0.129 | — |
| HGB, schedule | 0.709 | 0.332 | 0.128 | +0.000 … +0.010 |
| HGB, + PIT today | 0.730 | 0.362 | 0.125 | +0.021 … +0.032 |
| HGB, + inbound aircraft | 0.826 | 0.649 | 0.092 | +0.117 … +0.127 |
| HGB, + weather | **0.830** | **0.653** | **0.091** | +0.122 … +0.132 |
| HGB, leaky (ignores C) | 0.885 | 0.779 | 0.068 | — |
| LR, schedule / + PIT / + inbound / + weather / leaky | 0.713 / 0.729 / 0.794 / 0.796 / 0.853 | | | |

What the results show:

- **The inbound aircraft carries almost all the gain.** When the inbound is `late_to_leave`, 78% of
  departures are late; when it has already `arrived`, 6% are. Weather adds little on top.
- **The fold-to-fold spread is about 0.02 AUC.** This is the honest error bar on month-to-month
  performance.
- **Failure case: morning flights.** Before 09:00, AUC goes only from 0.604 (baseline) to 0.649. After
  09:00 it goes from 0.647 to 0.847. Morning aircraft usually overnighted at PIT, so there is no
  same-day inbound to observe.
- **Ignoring the cutoff would inflate AUC by a further 0.055.**
- **The forecasts are calibrated.** The reliability diagram stays close to the diagonal for both the
  baseline and HGB.
- **A data decision changed the result.** Moving the cancellation signals into the leaky set cost
  logistic regression 0.009 AUC (0.805 → 0.796), so LR had been leaning on that leak. HGB was
  unchanged at 0.830.

### Hand-check

`scripts/hand_check.py` picks 20 hard flights and recomputes 23 fields for each from the raw files,
using the `csv` module and `zoneinfo` and sharing no code with the pipeline. The flights cover DST
days, Arizona, Mountain, and Pacific inbounds, red-eyes past midnight, canceled and diverted inbounds,
an inbound landing 4 minutes before C, and a weather report at the cutoff minute.

All 20 match on every field, and an injected one-field error is caught. Reading the traces raised
three definition questions, written up in `results/hand_check.md`:

1. **Inbound canceled the evening before.** 382 departures look "late to leave" by about 8 h, but only
   17% are late, versus 82% for other late inbounds. This is observable at C, so it is not a leak. It
   does let trees recover cancellations through the delay value, which may explain why HGB was
   unaffected by the cancellation change.
2. **Diverted inbound.** 84 departures have a diverted inbound, which stays `airborne` because it has
   no arrival time. 80% of them are late.
3. **Red-eye arrivals.** An inbound that lands at 00:35 means the next departure is not "first of day".
   This is intended.

### Open problems

1. **Tail swaps.** BTS records the tail that actually flew, not the one assigned at C.
2. **Overdue and diverted inbounds** (hand-check items 1–2). Decide whether to add honest
   `overdue > X h` and `diverted` states.
3. **Morning flights.** Find a signal that works when there is no same-day inbound.
4. **One pipeline.** Port the prototype's unit tests to `src/pit_model/` and retire the duplicate
   January code path once the team agrees.

## January 2025 prototype (`src/toolchainproj/`)

Use Python 3.13 or later and [uv](https://docs.astral.sh/uv/). Run commands from
the repository root.

```bash
uv sync --locked
uv run python -m toolchainproj.main
```

The current entry point selects **January 2025** in `src/toolchainproj/main.py`.
It downloads and extracts the monthly BTS file if needed, selects PIT departures,
separates cancellations, normalizes both partitions, saves Parquet files, and
prints DuckDB summaries and an exploratory feature preview. Existing raw files
are reused; derived monthly Parquet files are replaced on a successful rerun.
The 36-month batch workflow is not implemented yet.

Outputs:

```text
data/flights/
├── On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2025_1.zip
├── On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2025_1.csv
└── processed/
    ├── pit_departures_2025_01.parquet
    └── pit_cancellations_2025_01.parquet
```

Query the existing Parquet files without rerunning acquisition or normalization:

```bash
uv run python -m toolchainproj.queryData
```

This opens an in-memory DuckDB connection with `departures` and `cancellations`
views. The examples check partition counts, summarize daily delays and
cancellations, and retrieve cancelled flights with populated labels. The command
prints up to ten rows per result; the query functions return complete pandas
DataFrames.

Run the automated checks:

```bash
uv run python -m unittest discover -s tests -v
```

## Development tracker

Update this table when completing a stage, and record the reason for changed
data rules in [dataPipelineJustification.md](dataPipelineJustification.md).

| Stage | Status | Evidence or remaining work |
|---|---|---|
| Environment and package layout | Implemented | `uv.lock`, `.python-version`, importable package, and runnable module entry points |
| Flight acquisition | Implemented (`scripts/download.py`) | 36 BTS months + 3 ASOS years, verified against `SHA256SUMS` |
| PIT target and cancellation split | Implemented for January | 3,004 non-cancelled departures and 67 cancellations retained separately |
| Data normalization | Implemented for PIT departures | Nullable numeric types, string identifiers, HHMM validation, UTC scheduled departures, and T−2h cutoffs |
| Parquet storage | Implemented | Two monthly files; saving and reloading preserves values, nulls, and dtypes |
| DuckDB analysis | Implemented | Direct SQL over Parquet; partition checks, daily summaries, and cancellation inspection |
| Validation | Implemented | Prototype unit tests (21); pandera schemas in `src/pit_model/checks.py`; per-step counts in `results/counts.csv`; 20-flight hand-check. Port the unit tests to `pit_model` |
| Processing at full study scale | Implemented (`src/pit_model/pipeline.py`) | Polars + DuckDB over all 36 months, inbound legs retained |
| Schedule and same-day features | Implemented | Tier 1 and tier 2; availability checked against the cutoff |
| Inbound-aircraft features | Implemented | Tier 3; missing tails (0) and first flights handled. Open: tail swaps, overdue and diverted inbounds |
| Weather pipeline | Implemented | KPIT ASOS; last report strictly before the cutoff, ≤ 3 h old; rule-based fills flagged |
| Baseline and model training | Implemented (`src/pit_model/evaluate.py`) | Hour × carrier baseline, logistic regression, HGB |
| Evaluation and experiment tracking | Implemented | 24 rolling folds, ROC/PR-AUC, Brier, reliability, before/after 09:00, day bootstrap, MLflow |
| Optional LLM extensions | Under consideration | Advisory extraction and an LLM predictor comparison; neither is implemented or committed scope |

## Verified January 2025 checks

The current pipeline reproduces the proposal's flight-data reference counts:

| Check | Result |
|---|---:|
| Nationwide source records | 539,747 |
| PIT departures before exclusions | 3,071 |
| Non-cancelled PIT departures | 3,004 |
| Retained cancellations | 67 |
| Cancellations with missing `DepDel15` | 65 |
| Cancellations with populated `DepDel15` | 2 |
| Non-cancelled departures delayed ≥15 minutes | 439, or 14.61% |

The two labelled cancellations explain why dropping missing labels alone is
insufficient. The tests also exercise valid zero labels, empty partitions,
midnight rollover, daylight-saving ambiguity, Parquet round trips, and SQL joins
that preserve counts. The latest completed test run passed all 21 tests; rerun
the command above after changes.

## Brief engineering justification and limits

- **Preserve raw data and track recipes.** Keep the nationwide source for audits
  and future inbound-leg extraction. `data/` is Git-ignored; code and dependency
  versions belong in Git. Raw-file hashes and experiment provenance are still
  outstanding.
- **Separate target eligibility from feature context.** Cancellation status
  determines exclusion from the target. Missing outcomes remain distinct from
  zero; negative departure delays retain their meaning as early departures.
- **Use typed, queryable storage.** Pandas provides inspectable normalized
  DataFrames, Parquet preserves their types and nulls, and DuckDB queries the
  files directly. The detailed decision record explains the current pandas
  implementation and the proposed move to Polars for broader processing.
- **Make time and availability explicit.** PIT schedules are converted from
  `America/New_York` to UTC. Actual departure and arrival timestamps still need
  rollover and destination-time-zone handling before inbound features are built.
  Weather observation time and publication time also need an explicit policy.
- **Keep preprocessing inside the evaluation protocol.** Fit scaling, imputation,
  categorical encoding, and the baseline on training folds only. No numerical
  feature scaling or model fitting has been implemented yet.

**Cancellation timing limitation:**
`retrospective_same_day_prior_cancellations` counts final cancellation records
whose schedules precede a flight's T−2h cutoff on the same local day. BTS does
not establish when each cancellation became known. This proxy can leak future
information and is restricted to exploration or an explicitly leaky comparison.
It is not saved in the normalized departures Parquet. Full-day cancellation
totals printed by DuckDB are also retrospective summaries. An honest model must
use verified availability timestamps or omit the unavailable feature.

The current loader returns PIT-origin records only; the raw nationwide file is
preserved, but inbound legs have not yet been extracted. The proposal's weather
and inbound-coverage figures have not been independently reproduced by this
repository's current pipeline.

## Next development steps

The original steps 1–4 (SHA256 verification, full-period Polars/Pandera processing,
KPIT weather, inbound tiers with a 20-flight hand-check, baseline and rolling
evaluation) are implemented in `src/pit_model/` and `scripts/`. What remains is listed
under [Open problems](#open-problems).

## Optional LLM extensions to consider

Neither idea changes the committed four-tier study yet. Discuss scope with the
team and clarify any course requirements for an LLM/agent, evaluation, and
deployment with the instructors. These requirements and external archive
availability have not been verified for these extensions. The **deletion test**
is whether removing the LLM measurably worsens extraction or prediction.

### 1. FAA delay advisories as a fifth feature tier

Explore FAA ATCSCC ground-stop, ground-delay-program, and airspace-flow-program
advisories as destination or route context beyond the current four tiers.
First check whether usable 2023–2025 historical text and issue timestamps can be
obtained. FAA ASPM may be another source, but access may require an account.
Time-box this feasibility check to about one day; defer the idea if access or
historical availability cannot be established.

- Start with regex/rules to extract affected airports, program type, start/end
  times, average delay, and cause where present. Send unresolved messages to an
  LLM returning fixed-schema JSON with explicit missing/uncertain values.
- Validate the JSON structure and normalized tabular output, using Pandera for
  the latter. Check airport codes, units, time zones, and time ordering. Preserve
  source text, issue times, parser/model versions, and extraction provenance.
- Use only advisory versions published and available before a flight's T−2h
  cutoff. Later updates and final summaries can leak future information; a
  program start time alone does not establish availability.
- Hand-label about 100 representative advisories, keep evaluation examples out
  of prompt/rule tuning, and compare regex alone with regex plus LLM. Report
  field-level extraction accuracy, coverage, failures, cost, and latency.
- Separately compare tier 4 against tier 5 on the same rolling flight folds.
  Extraction improvement does not by itself establish predictive improvement.

### 2. LLM as a competing predictor

Run a bounded experiment on roughly 2,000 held-out flights, giving the LLM the
same eligible tier features as the conventional models and requesting a delay
probability. Fix and log the prompt, model/version, settings, sampling method,
and invalid-output policy; compare all predictors on that same sample using
Brier score and reliability diagrams, alongside cost and latency. Treat the
relative performance as an empirical question.

A pretrained LLM may remember historical storms or outages in the evaluation
period. Identical input features do not guarantee identical prior information.
Where a documented training cutoff and suitable data exist, compare periods
before and after it as a diagnostic; this does not prove absence of
contamination, and time-related performance changes can have other causes.
Keep this experiment separate from claims of honest T−2h predictive performance.
A natural-language SQL/chat interface is outside these proposed extensions.

## Outstanding submission deliverables

These reflect the project proposal and course syllabus. Submission dates and
submission status have not been verified here.

- [ ] Team-review and finalize the existing one-page proposal; confirm submission.
- [ ] Produce the 7-minute presentation and prepare for questions.
- [ ] Write the short report covering the question, data decisions, temporal
  protocol, model comparisons, calibration, uncertainty, and limitations.
- [ ] Package the code and required data for submission. The proposal anticipates
  roughly 1 GB of raw flight data and suggests a downloader plus checksums;
  confirm the large-data packaging arrangement against the course's data-and-code
  ZIP requirement.
- [ ] Verify a fresh checkout can reconstruct the environment, acquire and verify
  inputs, reproduce processing, and regenerate the reported results.
- [ ] Complete collaborator, source, and AI-assistance attribution, and have each
  contributor review the work they need to explain and defend.

## Code and supporting documentation

| Location | Purpose |
|---|---|
| [loadData.py](src/toolchainproj/loadData.py) | Download/extract monthly flights, partition PIT records, and return normalized frames |
| [processData.py](src/toolchainproj/processData.py) | Normalize fields, save Parquet, inspect exclusions, and calculate the retrospective proxy |
| [queryData.py](src/toolchainproj/queryData.py) | Open Parquet-backed DuckDB views and run example SQL queries |
| [main.py](src/toolchainproj/main.py) | Run the current January flight-data workflow |
| [tests/](tests/) | Pipeline, storage, and SQL checks |
| [scripts/download.py](scripts/download.py) | Full study: download all raw files and verify `SHA256SUMS` |
| [src/pit_model/pipeline.py](src/pit_model/pipeline.py) | Full study: raw → UTC legs → modeling table with all four tiers; logs row counts |
| [src/pit_model/checks.py](src/pit_model/checks.py) | Full study: pandera schemas (stop on failure) |
| [src/pit_model/evaluate.py](src/pit_model/evaluate.py) | Full study: baseline, LR, HGB per tier; rolling folds, metrics, bootstrap, figure, MLflow |
| [scripts/hand_check.py](scripts/hand_check.py) | Full study: 20 hard flights recomputed from raw, independent of the pipeline |
| [dataPipelineJustification.md](dataPipelineJustification.md) | Detailed decisions, assumptions, verification rules, and AI-assistance disclosure |

The project scope and team roles above follow Team 17's proposal. Course notes,
the syllabus, and the proposal are stored locally under `resources/`, which is
Git-ignored. OpenAI Codex assisted with the current pipeline, tests, and
documentation, including this README; see the detailed disclosure in the
justification document. Claude Code (Anthropic) assisted with `src/pit_model/`, `scripts/`, and the
"Full study" sections of this README.
