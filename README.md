# Is Your Flight Already Late?

Team 17's final project for **06-763 Systems and Toolchains for AI Engineers**.
We ask: **two hours before a scheduled departure from Pittsburgh International
Airport (PIT), can we predict whether the flight will depart at least 15 minutes
late, and how much do airport conditions, inbound aircraft, and weather improve
on the schedule alone?** The intended users are travelers and airport or airline
operations staff.

**Current status:** the full 2023–2025 flight/weather pipeline has run and passed
handoff checks: 72 monthly files, 127,319 operated PIT targets, 1,818 retained
cancellations, and an eligible weather report matched to every target. The
independent audit passed all 20 cases ×37 fields; all 52 tests pass. A first
2024-01 temporal fold ran successfully. Data is ready for offline modelling
under the documented availability assumptions; the full 24-fold model study
remains to run. See [the full validation report](pipelineValidation.md) for
coverage, missingness, conflict handling and evidence paths.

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

The entry point defaults to **all 36 months, 2023–2025 inclusive**. It processes
one month at a time: download/extract if needed, select PIT records, normalize,
split cancellations, and save two Parquet files. Only file paths accumulate
across months. It then prints DuckDB summaries for the selected period.
Existing raw files are reused; derived monthly files are rebuilt and replaced.
An error names the failed month and stops the run, preserving earlier outputs.
Rerunning reprocesses earlier months from their cached raw files.

For a smaller check using the existing January file:

```bash
uv run python -m toolchainproj.main --start-year 2025 --end-year 2025 --month 1
```

Omit `--month` to process every month of the selected inclusive year range.
When using `--month`, start and end year must match.

Use the **Reporting Carrier On-Time Performance** files, for example
`On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2023_1.zip`.
The quarterly `Origin_and_Destination_Survey_DB1BTicket` files are a different
dataset and do not supply this project's departure-delay labels. Monthly URLs
are generated explicitly; an HTTP download URL does not expand shell wildcards.

The processing path is **raw CSV → Polars → normalized Parquet → DuckDB**.
`pl.scan_csv(..., infer_schema=False)` starts a lazy CSV scan with string columns,
preserving identifiers and HHMM values. The PIT filter runs before `collect()`
materializes the selected records; normalization then uses eager Polars column
operations for inspectable validation. A separate scalar scan counts nationwide
rows for the audit. CSV filtering still requires reading the source file.

The loader now returns Polars DataFrames. For an interactive inspection:

```python
from toolchainproj.loadData import load_flight_month

departures, cancellations = load_flight_month(2025, 1)
print(departures.schema)
print(departures.select("FlightDate", "CRSDepTime", "DepDel15").head())
```

Outputs (72 monthly Parquet files after a successful full run):

```text
data/flights/
├── On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2023_1.zip
├── On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2023_1.csv
├── ...
└── processed/
    ├── pit_departures_2023_01.parquet
    ├── pit_cancellations_2023_01.parquet
    ├── ...
    ├── pit_departures_2025_12.parquet
    └── pit_cancellations_2025_12.parquet
```

Query the existing Parquet files without rerunning acquisition or normalization:

```bash
uv run python -m toolchainproj.queryData
# Query just the existing January files:
uv run python -m toolchainproj.queryData --start-year 2025 --end-year 2025 --month 1
```

This opens an in-memory DuckDB connection with `departures` and `cancellations`
views over explicit monthly file lists. Every requested pair must exist; missing
months raise an error instead of silently querying an incomplete study. The
examples check partition counts, summarize daily delays and
cancellations, and retrieve cancelled flights with populated labels. The command
prints up to ten rows per result; the query functions return complete pandas
DataFrames.

Run the automated checks:

```bash
uv run python -m unittest discover -s tests -v
```

## Print the modelling-team insights

For one readable summary of the saved full-period handoff, run:

```bash
uv run python -m toolchainproj.dataInsights
```

This prints flight/label/cancellation counts, yearly delay rates, weather-report
coverage, missing predictor counts, arrival-clock issues, independent-audit
results, the first-fold execution check and modelling limitations. The delay
rate is calculated from counts of operated targets, not all source rows.

The single Python entry point is:

```python
from toolchainproj.dataInsights import print_modelling_summary

print_modelling_summary()
```

The command reads `readiness.json`, `coverage_monthly.csv` and
`readiness_manifest.json` under `results/study/`. It checks the two report hashes
and reconciles their counts before printing. It displays the saved audit time;
it does not download data, rebuild Parquet, train models, rerun validation or
rewrite reports. To inspect a copied evidence folder, use
`--results-dir path/to/evidence`.

If reports are missing or you have changed/rebuilt the datasets, refresh the
full audit with `uv run python scripts/check_modelling_readiness.py` first. That
audit requires the completed pipeline, independent-check and first-fold
artifacts. Detailed daily DuckDB queries remain available through
`toolchainproj.queryData`; the summary is the normal modelling-team entry point.

## Run the optional study extension

The useful changes from [`feature/full-pipeline-models` at `c5a8872`](https://github.com/zerriet/toolchainsProj/tree/c5a8872)
were selectively adapted into [`src/toolchainproj/study/`](src/toolchainproj/study/).
Our current modules, monthly output files, and original tests are retained. The
branch was not merged wholesale, and its reported model scores are not adopted.

Start with a small weather acquisition and feature-table inspection:

```bash
uv run python -m toolchainproj.study.download --start-year 2025 --end-year 2025 --month 1 --weather-only
uv run python -m toolchainproj.study.pipeline --start-year 2025 --end-year 2025 --month 1
```

Weather is downloaded annually, even for this one-month flight selection. The
study builder reuses `data/flights/`, verifies the ZIP against the teammate's
recorded snapshot, and re-extracts the CSV. It does not replace the existing
`data/flights/processed/` monthly files. New outputs are:

| Location | Content |
|---|---|
| `data/weather/kpit_YEAR_layers4_v1.csv` and `.json` | Four-layer ASOS request, locally recorded hash, URL, and acquisition metadata |
| `data/study/interim/pit_legs.parquet` | All selected legs touching PIT, including cancellations and inbound flights |
| `data/study/clean/pit_departures.parquet` | Validated operated targets plus feature/audit columns |
| `data/study/clean/manifest.json` | Exact period, raw/output hashes, code identity, and availability assumptions |
| `results/study/` | Counts, audit reports, metrics, predictions, reliability diagram, evaluation manifest, and local MLflow database/artifacts |

Once ready to acquire and validate the full study, these commands default to
2023–2025. They download large flight archives if missing:

```bash
uv run python -m toolchainproj.study.download
uv run python -m toolchainproj.study.pipeline
uv run python -m toolchainproj.study.hand_check
uv run python -m toolchainproj.study.evaluate --folds 1
# After inspecting the first fold:
uv run python -m toolchainproj.study.evaluate
```

The full audit requires all 20 specified cases; a January-only table cannot
satisfy that coverage. January alone also cannot evaluate the proposed
2024–2025 folds with 2023 training history. The builder writes a single selected
study table, replacing its previous study table; it is not an append operation.
Inspect `manifest.json` before evaluating it.

Default evaluation compares schedule → same-day gate events → weather, using
only training-fold preprocessing. Inbound features are separately opt-in because
BTS records final aircraft assignments, with no assignment history proving that
tail was known at T−2h. Deliberately leaky columns also require an explicit flag:

```bash
uv run python -m toolchainproj.study.evaluate --include-retrospective-inbound --include-leaky --output-dir results/study/assumptions
```

Weather matching assumes a **10-minute availability lag**, requires availability
strictly before T−2h, and rejects observations more than three hours old.
`--weather-lag-minutes` on the builder supports sensitivity checks. This lag is
an assumption, not a verified publication timestamp. Keep resulting tables and
runs separate when comparing assumptions. The schedule and gate-event features
also rely on retrospective BTS records as proxies for real-time information.

## Development tracker

Update this table when completing a stage, and record the reason for changed
data rules in [dataPipelineJustification.md](dataPipelineJustification.md).

| Stage | Status | Evidence or remaining work |
|---|---|---|
| Environment and package layout | Implemented | `uv.lock`, `.python-version`, importable package, and runnable module entry points |
| Flight acquisition | Full period verified | 36/36 ZIP hashes match snapshot; 20,928,579 nationwide rows scanned |
| PIT target and cancellation split | Full period verified | 127,319 operated targets; 1,818 cancellations retained, including 69 labelled cancellations |
| Data normalization | Full monthly period run | Nullable numeric types, string identifiers, HHMM validation, UTC scheduled departures, and T−2h cutoffs |
| Parquet storage | Implemented | Two monthly files; saving and reloading preserves values, nulls, and dtypes |
| DuckDB analysis | Implemented | Direct SQL over one or multiple monthly pairs; exact-period file checks, daily summaries, and cancellation inspection |
| Validation | Full handoff checks passed | 20×37 independent checks, all-source monthly reconciliation, schema/cutoff/hash checks; 52 tests |
| Polars processing and study scale | Full period run | 258,269 PIT-touching legs; monthly/study source fields reconcile |
| Schedule and same-day features | Implemented with availability assumptions | Gate events before cutoff; final cancellation cannot erase earlier gate events; retrospective cancellation proxy stays exploratory |
| Inbound-aircraft features | Implemented; evaluation opt-in | DST-safe scheduled arrivals, cutoff event status, missing-tail handling; final tail assignment remains retrospective |
| Weather pipeline | Full period run | 30,862 usable reports; 100% target report matching, with measurement nulls preserved; 2 conflicting rows quarantined |
| Baseline and model training | First real temporal fold passed | Train 2023/test Jan 2024; seven prediction columns, 3,175 rows; full-study evaluation pending |
| Evaluation and experiment tracking | First fold recorded | Metrics, calibration, bootstrap and MLflow artifacts under results/study/first_fold; 24-fold study pending |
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
that preserve counts. The latest completed test run passed all 52 tests; rerun
the command above after changes. The Polars migration also matched every value,
column type, and row order in both January partitions against the previous
pandas implementation, and the January pipeline ran successfully with DuckDB.
The 36-month integration test substitutes tiny source ZIPs for HTTP transfers;
it verifies extraction, monthly outputs, cross-year SQL, raw-file reuse, rerun
behavior, and failure handling. The separately executed real full-period run
now supplies acquisition and validation evidence in
[pipelineValidation.md](pipelineValidation.md).

## Brief engineering justification and limits

- **Preserve raw data and track recipes.** Keep the nationwide source for audits
  and inbound-leg extraction. `data/` and generated experiment outputs are
  Git-ignored; code, dependency versions, and the historical checksum snapshot
  belong in Git. The study writes input/output hashes and experiment provenance.
- **Separate target eligibility from feature context.** Cancellation status
  determines exclusion from the target. Missing outcomes remain distinct from
  zero; negative departure delays retain their meaning as early departures.
- **Use typed, queryable storage.** Polars reads and normalizes the CSV directly
  and writes Parquet with preserved types and nulls; DuckDB queries those files
  without importing them into a persistent database. Pandas remains available
  for DuckDB query results. The detailed decision record explains the migration.
- **Make time and availability explicit.** PIT schedules are converted from
  `America/New_York` to UTC. The study derives scheduled arrivals from UTC
  departures plus BTS `CRSElapsedTime`, auditing destination clock consistency.
  Weather observation time plus the recorded assumed lag controls eligibility.
- **Keep preprocessing inside the evaluation protocol.** Fit scaling, imputation,
  categorical encoding, and the baseline on training folds only. This is now
  implemented in the optional evaluator, leaving normalized source data intact.

**Cancellation timing limitation:**
`retrospective_same_day_prior_cancellations` counts final cancellation records
whose schedules precede a flight's T−2h cutoff on the same local day. BTS does
not establish when each cancellation became known. This proxy can leak future
information and is restricted to exploration or an explicitly leaky comparison.
It is not saved in the normalized departures Parquet. Full-day cancellation
totals printed by DuckDB are also retrospective summaries. An honest model must
use verified availability timestamps or omit the unavailable feature.

The original loader returns PIT-origin records; the study separately extracts
PIT arrivals from the same nationwide cache. A real-January study check read
6,138 PIT-touching legs, found no arrival-clock mismatches, and retained the same
3,004 operated targets and 439 delayed labels. That check intentionally used an
empty weather frame. Full-period data and inbound matching have since been checked; see the
[validation report](pipelineValidation.md). Complete model-performance results
still require all proposed folds.

## Next development steps

1. Hand over the validated study Parquet, manifests, variable dictionary and
   [validation report](pipelineValidation.md). Preserve source nulls and fit
   model preprocessing only on each training fold.
2. Review weather-code missingness, the 17 arrival-clock audits, and availability
   assumptions. Keep retrospective inbound/leaky experiments explicitly labelled.
3. Run all 24 proposed temporal folds. First-fold execution succeeded; it is not
   the final study result or a model-selection criterion.
4. Regenerate complete study tables/plots/intervals and finish the presentation,
   report and fresh-checkout reproduction evidence.

The L3–L5 review supports the current Polars → Parquet → DuckDB design. It added
finite-measurement validation and identified the next hardening tasks: complete
schemas/units and candidate flight-key audits; input/configuration manifests;
query-plan inspection; and an explicit allowlist of
features available at T−2h. See the [course review in the decision record](dataPipelineJustification.md#review-against-l3l5-course-materials-11-november-2026).
Explicit multi-month query selection has since been implemented.
The sensor demo's median filling and automatic column dropping are not applied
to the source flight records.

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
| [dataInsights.py](src/toolchainproj/dataInsights.py) | Print the saved modelling-team insights through `print_modelling_summary()` or its module CLI |
| [queryData.py](src/toolchainproj/queryData.py) | Open Parquet-backed DuckDB views and run example SQL queries |
| [main.py](src/toolchainproj/main.py) | Run a selected month or inclusive year range, defaulting to 2023–2025 |
| [study/](src/toolchainproj/study/) | Optional verified ingestion, feature construction, Pandera gates, independent audit, and evaluation |
| [tests/](tests/) | Original pipeline/storage/SQL checks plus study regressions and estimator/MLflow smoke tests |
| [study review](resources/study%20review.md) | Local course-to-code study exercises; `resources/` remains Git-ignored |
| [check_modelling_readiness.py](scripts/check_modelling_readiness.py) | Reconcile the complete monthly/study handoff, hashes, weather selection, audit and first-fold artifacts |
| [pipelineValidation.md](pipelineValidation.md) | Observed full-period run, readiness checks, limitations and evidence paths |
| [variableDictionary.md](variableDictionary.md) | Modelling handoff: source/derived fields, processing, missing values, exact feature tiers, and T−2h eligibility |
| [dataPipelineJustification.md](dataPipelineJustification.md) | Detailed decisions, assumptions, verification rules, and AI-assistance disclosure |

The project scope and team roles above follow Team 17's proposal. Course notes,
the syllabus, and the proposal are stored locally under `resources/`, which is
Git-ignored. OpenAI Codex assisted with the current pipeline, tests, and
documentation, including this README. The study extension adapts teammate code
from `c5a8872`, whose README credits Claude Code; Codex assisted the integration,
corrections, and new tests. See the detailed disclosure in the justification document.
