# Is Your Flight Already Late?

Team 17's final project for **06-763 Systems and Toolchains for AI Engineers**.
We ask: **two hours before a scheduled departure from Pittsburgh International
Airport (PIT), can we predict whether the flight will depart at least 15 minutes
late, and how much do airport conditions, inbound aircraft, and weather improve
on the schedule alone?** The intended users are travelers and airport or airline
operations staff.

**Current status:** the January 2025 flight-data pipeline runs through download,
normalization, Parquet storage, and DuckDB queries. Full-period acquisition,
weather ingestion, inbound-leg processing, model training, and evaluation remain
outstanding. The existing delay percentages are descriptive statistics, not
model performance results.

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

## Run the current pipeline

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
| Flight acquisition | Partial | January 2025 downloaded and extracted; automate all 36 months and add SHA256 verification |
| PIT target and cancellation split | Implemented for January | 3,004 non-cancelled departures and 67 cancellations retained separately |
| Data normalization | Implemented for PIT departures | Nullable numeric types, string identifiers, HHMM validation, UTC scheduled departures, and T−2h cutoffs |
| Parquet storage | Implemented | Two monthly files; saving and reloading preserves values, nulls, and dtypes |
| DuckDB analysis | Implemented | Direct SQL over Parquet; partition checks, daily summaries, and cancellation inspection |
| Validation | Partial | Automated checks cover normalization, time boundaries, storage, and queries; add Pandera schemas and monthly audit records |
| Processing at full study scale | Outstanding | Implement the proposed Polars processing and retain the inbound legs required for aircraft histories |
| Schedule and same-day features | Partial | Cutoff timestamps and an exploratory cancellation proxy exist; complete schedule features and verify information availability |
| Inbound-aircraft features | Outstanding | Match aircraft legs, handle missing tails and first flights, and establish what was known at T−2h |
| Weather pipeline | Outstanding | Acquire KPIT observations, validate coverage and units, save Parquet, and match eligible reports to flight cutoffs |
| Baseline and model training | Outstanding | Implement the hour × carrier baseline, logistic regression, and gradient-boosted trees |
| Evaluation and experiment tracking | Outstanding | Rolling monthly folds, calibration and discrimination metrics, morning comparisons, uncertainty intervals, and MLflow provenance |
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

1. Add raw-file SHA256 verification and a monthly audit trail, then expand flight
   acquisition beyond the January example. Add the proposed Polars and Pandera
   stages with checks that row counts reconcile.
2. Start the KPIT weather pipeline with January 2025 and a preceding observation
   buffer. Inspect missing markers, units, duplicate reports, and coverage before
   implementing the latest-eligible-report join and observation-age checks.
3. Extract inbound legs and build feature tiers with explicit availability rules.
   Hand-check approximately 20 flights end to end, including morning departures,
   midnight, and daylight-saving boundaries.
4. Establish the baseline and rolling evaluation before tuning models. Log runs
   and compare each feature tier against the same folds and reference baseline.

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
| [dataPipelineJustification.md](dataPipelineJustification.md) | Detailed decisions, assumptions, verification rules, and AI-assistance disclosure |

The project scope and team roles above follow Team 17's proposal. Course notes,
the syllabus, and the proposal are stored locally under `resources/`, which is
Git-ignored. OpenAI Codex assisted with the current pipeline, tests, and
documentation, including this README; see the detailed disclosure in the
justification document.
