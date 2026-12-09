# Revision history

A running, chronological record of what changed in the data pipeline, why, and
how it was checked. Add a new entry at the bottom for each change. Keep entries
short and link to the commit, issue or discussion that holds the detail.

Entry format: **ID — date — author(s)**, then *What*, *Why*, *Files*, *Verified by*.
Decisions that change the project's scope or the proposal are marked **Decision**.

---

## Part 1: Pipeline history before the November 13 review

### R1 — 2026-11-09 — Mark — `6807f89` initial data pipeline draft
- *What:* First pandas pipeline for January 2025 PIT departures (`src/toolchainproj/`).
  Downloads the BTS month, separates cancelled flights from operated targets,
  normalizes types, and saves Parquet.
- *Why:* Proposal proof-of-concept.

### R2 — 2026-11-09 — Mark — `81db186` revision of the pipeline draft
- *What:* Added DuckDB queries over the Parquet partitions, a retrospective
  same-day cancellation feature (explicitly labelled as leaky), and
  `dataPipelineJustification.md`.

### R3 — 2026-11-11 — Mark — `8d52d0d` version 3: weather and flight data
- *What:* Full 2023–2025 PIT study pipeline (`study/`): SHA256-verified inputs,
  KPIT weather with a 10-minute lag and 180-minute maximum age, quarantine of
  conflicting weather reports, inbound-aircraft and same-day features cut at
  T−2h, `leak_*` comparison columns, manifests, row counts and 52 tests.
- *Verified by:* `pipelineValidation.md`. 127,319 operated targets, 1,818
  cancellations kept separate, and a 20-case hand audit across 37 fields.

### R4 — 2026-11-11 — Mark — `b616eb7` version 4
- *What:* Added `dataInsights.py` and README updates.

### R5 — 2026-11-11 — Charlie — `a7b7e8f` removed IDE files

### R6 — 2026-11-12 — Charlie — `04a35a9` new download pipeline
- *What:* Moved the earlier pipeline to `legacy/`. New `src/downloader/` with
  resumable downloads for nationwide BTS (converted to Parquet), ASOS weather
  for 362 stations, and OurAirports runways.

### R7 — 2026-11-12 — Charlie — `d933a58` new data processing
- *What:* `src/data_preparation/`: Pandera validation of the raw inputs, BTS UTC
  conversion, ASOS consolidation, runway preprocessing, and nationwide monthly
  feature tables (traffic counts, recent delays, previous leg, weather, runway
  wind angle).

### R8 — 2026-11-12 — Charlie — `b259ffb` dataset and dataloader
- *What:* `src/dataset/` with a chronological 80/10/10 split, `FlightDelayDataset`
  and a batch `FlightDelayDataLoader`. Target: signed departure delay in minutes.

---

## Part 2: The November 13 review and team decisions

### R9 — 2026-11-13 — Mark (with Claude) — artifact audit
- *What:* Compared the proposal, `datapipelineJustification.md` and the current
  code. Found that the justification described the legacy pipeline, and that
  `src/` departed from the proposal on scope, target, split, cancellation
  handling, SHA256 checks and DuckDB use, with no record of why.
- *Leakage risks found:* cancelled and diverted flights were dropped before
  features were built; a filter dropped rows using actual departure and arrival
  times (tail swaps); weather could match a report time-stamped exactly at the
  cutoff, with no publication lag; ASOS values were forward-filled with no
  record of age; and turnarounds were filled with the whole month's median.
- *Also found:* PIT↔Palm Beach flights (350 each way) were excluded because
  `airportsdata` now lists Palm Beach as `DJT`, so BTS's `PBI` had no time zone.

### R10 — 2026-11-13 — Team (Charlie, Xinran, Mark) — decisions from discussion
- **Decision, scope:** PIT departures only (Xinran). All flights into and out of
  PIT are kept as feature inputs. Feature code is keyed by origin airport, so
  Charlie's proposed nationwide experiment can be added later.
- **Decision, target:** the pipeline provides delay in minutes. The modelling side
  derives ≥ 15 min, and later the classes under 15 / 15–59 / 60+. Regression on
  minutes performed barely better than predicting the median (Xinran).
- **Decision, evaluation:** the modelling side builds rolling-origin monthly folds
  (expanding window; 2024 for model selection, later months for testing). The
  pipeline outputs one time-sorted table and no longer splits the data. A shuffled
  split was rejected (L8). Monthly AUC ranged from about 0.78 to 0.86, which is why
  one test period isn't enough.
- **Decision, normalisation:** no scaling, imputation or missing indicators in the
  pipeline, because those are fitted per fold by the modelling side. Rule-based
  fills are kept as separate `_filled` columns. Columns get model-ready types and
  units: minutes as floats, integers, booleans, text categoricals.
- **Decision, features:** Xinran's tier specification t1–t4 plus a leaky
  comparison set, ported from the validated legacy logic. Charlie's extra features
  are assigned by information source: ±30-minute scheduled counts (including
  later-cancelled flights) → t1; recent departures 2–4 h before → t2; runway–wind
  angle and weather age → t4. Open runway count is dropped (constant at PIT).
- **Decision, real-time lag:** every observed event (weather reports, inbound
  departures and arrivals, earlier PIT departures) counts only if
  `event time + 10 min < cutoff`. Weather maximum age is 180 min. Both are stated
  assumptions, because BTS and IEM don't record publication times.
- **Decision, cancelled inbound legs:** they stay as inbound candidates. At the
  cutoff they appear as "overdue"; excluding them would use their final
  cancellation status, which is a leak.
- **Decision, tail-swap filter:** removed and replaced with a `tail_swap_suspected` flag.
- **Decision, data range:** 2023-01 to 2026-08 (20 test months). This is a
  deliberate change from the proposal's 2023–2025.
- **Decision, provenance:** a manifest (git commit, input hashes, row counts per
  step, settings) so modelling runs can log the data version to MLflow.
- **Deferred:** the live demo; the LLM baseline (the proposal says no LLM); the
  nationwide experiment.

---

## Part 3: Revision work (branch `mark/charlie-revision`)

Planned order: phase 0 tests → 1 labels → 2 feature population → 3 tiered
features → 4 model-ready types → 5 single output table, loader and manifest.
Later round: 6 validation gates, 7 SHA256 and DuckDB reports, 8 extra tiers,
9 documentation.

<!-- Entries are added below as each phase is completed. -->

### R11 — 2026-11-13 — Mark (with Claude) — phase 0: test scaffold
- *What:* Added `pytest` as a dev dependency and a `tests/` suite built from small
  hand-made frames (`tests/conftest.py`), so each timing rule is tested at its
  exact boundary.
- *Files:* `pyproject.toml`, `uv.lock`, `tests/`.
- *Verified by:* 56 tests pass (`uv run pytest`).

### R12 — 2026-11-13 — phase 1: labels
- *What:* The label stays `dep_delay_minutes` (signed minutes). BTS's `DepDel15`
  is now loaded and checked against it. Added `cutoff_utc` and
  `label_known_utc` (actual departure + 10 min) for the fold-boundary rule.
- *Files:* `src/utils/constants.py`, `src/data_preparation/schema.py`, `table.py`.
- *Verified by:* tests at −5, 0, 14, 15, 16 and 240 min; the schema blocks a
  `DepDel15` that disagrees with the delay.

### R13 — 2026-11-13 — phase 2: feature inputs versus targets
- *What:* Cancelled and diverted flights stay in the feature inputs. The target
  is operated PIT departures, **diverted included** (they left the gate; legacy
  did the same). An operated flight without `DepDelay` raises an error instead of
  being dropped. The tail-swap filter is replaced by `tail_swap_suspected`.
  Charlie's PBI/DJT exclusion is replaced by a manual time zone for `PBI`, which
  restores 350 PIT→Palm Beach departures.
- *Also:* scheduled arrivals whose clock disagrees with departure + elapsed time
  are set to null (legacy's rule) instead of dropping the flight. Actual times are
  computed as scheduled + delay in UTC, which avoids nonexistent local clock times
  on daylight-saving nights. Negative durations no longer remove rows.
- *Files:* `src/data_preparation/preprocess/bts.py`, `table.py`, `validated_raw.py`.
- *Verified by:* tests for a cancelled neighbour, a diverted target, a tail swap,
  Palm Beach, an inconsistent arrival and a DST night.

### R14 — 2026-11-13 — phase 3: tiered features at the cutoff
- *What:* Rewrote `features.py` with Xinran's tiers, ported from the validated
  legacy SQL (now DuckDB, keyed by origin airport): t1 timetable counts and first
  flight of the day; t2 same-day and recent departures; t3 inbound status and
  known delay; t4 weather. The 10-minute lag applies to every observed event.
  Added the `leak_*` comparison columns.
- *Weather:* rewrote `preprocess/asos.py` from the legacy normalization: all four
  sky layers (downloader updated, old cache files refetched); conflicting reports
  quarantined to `data/quarantine/`; no forward-filling; `_filled` columns for
  gust, ceiling and calm-wind runway angle; weather-code flags.
- *Bug caught by the gate:* IEM pads `VV` (obscured sky) as `"VV "`. Without
  stripping it, dense fog would have counted as "no ceiling".
- *Weather download default:* the target airport only; `--location all` for every station.
- *Files:* `features.py`, `preprocess/asos.py`, `src/downloader/asos.py`, `scripts/01_download.py`.

### R15 — 2026-11-13 — phase 4: model-ready types (normalisation)
- *What:* No `Duration` or timestamp columns among the features; minutes are
  Float64, counts Int32, calendar fields Int8, flags Boolean, categoricals String.
  IDs and dates (flight number, `FlightDate`, `Year`, tail number) are metadata,
  not features. Removed the whole-month median fill and the zero-fill of delay
  causes. No scaling or imputation in the stored data: fitted per fold.
- *Files:* `table.py`, `schema.py` (`features_schema`, the data contract).

### R16 — 2026-11-13 — phase 5: one table, loader and provenance
- *What:* `scripts/02_prepare_data.py` writes one time-sorted
  `pit_departures.parquet`, `row_counts.csv` and `manifest.json` (git commit,
  input hashes, settings, counts). Removed the 80/10/10 splitter
  (`scripts/03_split_data.py`) and `months.py`. `FlightDelayDataset` selects a
  time window and a tier; the dataloader stays inside the window.
- *Files:* `scripts/02_prepare_data.py`, `src/data_preparation/provenance.py`, `src/dataset/`.

### R17 — 2026-11-13 — verification against the legacy validated table
- 2023–2025 build: 258,269 legs, 129,137 PIT departures, 1,818 cancelled,
  **127,319 targets**, 17 inconsistent arrivals, 2 quarantined weather reports,
  every target matched to weather, late share 16.05%. All identical to legacy.
- Row-by-row with lag 0 (legacy's setting for flight events): inbound status,
  known delay, turnaround, first flight, leaky inbound delay and all weather and
  schedule features have 0 mismatches. `day_n_departed` is +1 on 32 rows, on days
  when a flight left the gate and was then cancelled (4 such flights). That is
  intended.
- Effect of the 10-minute lag: about 4,000 inbound legs move from
  arrived/airborne to overdue/not due.
- Docs updated because this round broke them: `PIPELINE.md`,
  `docs/dataset-and-dataloader.md`, `docs/dataset-columns.md`.

### Known remaining issues (next round)
- Raw Pandera validation still warns and drops failing rows instead of blocking
  or quarantining them (phase 6). The gate printed one runway-file warning
  (another airport's 362° heading).
- No upstream SHA256 check of BTS ZIPs (phase 7). The manifest hashes the
  converted Parquet inputs.
- `notebooks/03_explore_processed.ipynb` and `04_verify_splits.ipynb` describe
  the old outputs.
- The 2026 months were not built locally (no 2026 data on this machine).
- Justification document rewrite (phase 9).

---

## Part 4: LLM extension (branch `llm-icl`)

### R18 — 2026-11-14 — Andrew — in-context learning baseline
- **Decision, scope:** the LLM baseline deferred in R10 is added as an optional
  extension. It does not change the pipeline, the target or the folds.
- *What:* `scripts/08_llm_icl.py` gives local Gemma 4 models (Ollama, temperature 0)
  the same honest t1–t4 features as the trees, as CSV rows, plus labelled example
  flights from the 3 months before the test month, and asks for the probability of
  each outcome. `scripts/09_llm_results.py` scores the replies against the boosted
  trees, logistic regression and hour × carrier baseline on the same test flights,
  with day-level bootstrap CIs, and draws the figures.
- *Why:* tests whether a general model can rank delay risk without training, and
  whether examples or reasoning help.
- *Runs shown in the figures:*
  - Binary (15+ min late), thinking off: E2B, E4B, 12B and 26B with 0, 4, 16, 64
    and 256 examples, on 1,000 flights (50 per month × 20 months).
  - Binary, thinking budget: E4B and 26B with 0 examples, thinking off, 256 and
    1,024 tokens, on 100 flights.
  - Multiclass (under 15 / 15–59 / 60+ min): E4B and 26B with 0, 3, 15, 63 and 255
    examples, on 500 flights.
- *Files:* `scripts/08_llm_icl.py`, `scripts/09_llm_results.py`, `src/llm/icl.py`,
  `tests/test_llm_icl.py`.
- *Verified by:* 67 tests pass; 0% unparsed replies in every run shown.

### R19 — 2026-11-15 — Andrew — results (ROC AUC)
- *Binary vs examples:* the best LLM is 26B with no examples, 0.785 [0.751, 0.820].
  Boosted trees 0.866, logistic regression 0.821, baseline 0.739. Only 26B beats the
  baseline; E2B is at chance. Examples did not help 26B and mostly hurt.
- *Thinking budget:* thinking helped. 26B went from 0.709 (off) to 0.755 (256) to
  0.792 (1,024); E4B from 0.591 to 0.658. Only 100 flights, so the CIs are wide.
- *Multiclass:* 60+ min late, 26B reaches 0.721 at 3 examples vs 0.849 for the trees
  and 0.685 for the baseline. 15+ min late, 26B reaches 0.725 with no examples vs
  0.847 for the trees.
- *Files:* `results/llm/RESULTS.md`, `results/llm_multiclass/RESULTS.md` (not in git).

### R20 — 2026-11-15 — Mark (with Claude) — first full local test run
- *What:* ran data → modelling → LLM on an 18-core laptop and recorded the
  findings in [observationTestRunReport.md](observationTestRunReport.md).
- *Issues found:* (1) `09_llm_results.py` failed because `04`/`05` had not been
  run locally (`results/` is not in Git) and `08` doesn't check for their output;
  (2) `04_select.py` was far slower than documented (52 min for 154 of 360 fits,
  151 threads, loud fans), because the thread limit set in the main thread never
  reached joblib's worker threads; (3) no resume, no `--task` option, and the
  slowest jobs ran last; (4) only `gemma4:26b` was pulled, and the model stays
  loaded after a run; (5) the local table ends at 2025-12, so local test results
  cover 12 months, not 20.

### R21 — 2026-11-15 — Mark (with Claude) — modelling run-time fixes
- *What:* `src/ml_model/parallel.py` applies the OpenMP limit inside each worker
  thread (BLAS once around the run). `--jobs` defaults to cores ÷ 2, with
  `--threads-per-job`, in `04`, `05` and `07`. Jobs start largest first.
  `04_select.py` saves every finished fit to `results/selection_progress.jsonl`
  and resumes from it (`--fresh` starts over; records from another feature table
  are ignored), and gained `--task` and `--results-dir`.
- *Results unchanged:* thread settings change speed only. All 75 candidate scores
  for one month were identical old vs new, and the same settings were chosen.
- *Verified by:* 71 tests pass. One month of binary fits went from 202 s to 20 s.
  The full binary selection took ~3.5 min (was ~40 min). Ctrl+C after 30 s then a
  rerun resumed from 17 saved fits and chose the same settings.
- *Docs:* README now lists every command from setup to the LLM report, in order;
  its question names PIT and the 15-minute threshold. `MODELING_RESULTS.md` notes
  that its timings predate this fix.
- *Files:* `src/ml_model/parallel.py`, `src/ml_model/checkpoint.py`,
  `scripts/04_select.py`, `scripts/05_evaluate.py`, `scripts/07_analysis.py`,
  `tests/test_parallel_and_checkpoint.py`, `README.md`,
  `docs/modeling/MODELING_RESULTS.md`, `observationTestRunReport.md`.
- *Open:* `08` preflight check for `results/<task>/predictions.parquet` and
  model unloading (Andrew); Xinran to review the threading change and refresh the
  documented timings.

### R22 — 2026-11-15 — Mark (with Claude) — worker sizing adapts to the machine
- *Why:* R21's fixed default (cores ÷ 2 workers × 2 threads) was a guess, and
  the code runs on very different machines (an 18-core laptop, a 4-vCPU cloud
  machine, possibly CPU-limited containers).
- *Measured:* 30 selection fits on 18 cores: 18 workers × 1 thread 36 s, 9 × 2
  39 s, 6 × 3 47 s, 3 × 6 63 s. Each extra worker added about 0.07 GB, so memory
  doesn't limit the worker count.
- *What:* `plan_workers` picks one worker per usable core while there are more
  jobs than cores, and gives spare cores to each job as threads when there are
  fewer (e.g. 12 folds on 18 cores → 12 × 1; 1 job → 1 × 18; 4 vCPUs → 4 × 1).
  "Usable cores" come from joblib, which respects container CPU limits and CPU
  affinity, unlike `os.cpu_count()`. `--jobs` / `--threads-per-job` now default
  to automatic and override it when given. The plan is printed at the start.
- *Verified by:* 77 tests pass (sizing cases for several machine shapes). The
  full binary selection took 179 s (211 s with R21's default) and chose the same
  settings as `MODELING_RESULTS.md` round 2.
- *Files:* `src/ml_model/parallel.py`, `scripts/04_select.py`, `05_evaluate.py`,
  `07_analysis.py`, `tests/test_parallel_and_checkpoint.py`, `README.md`,
  `docs/modeling/MODELING_RESULTS.md`, `observationTestRunReport.md`.

### R23 — 2026-11-15 — Mark (with Claude) — verification rerun after the fixes
- *What:* reran `04_select.py --task binary`, `05_evaluate.py --task binary` and
  `09_llm_results.py --test` on the same laptop; results added to
  [observationTestRunReport.md](observationTestRunReport.md) ("Rerun after the fixes").
- *Run times:* `04` binary 3.3 min (was 154 of 360 fits in 52 min); `05` binary
  56 s (12 workers × 1 thread); `09 --test` succeeded (it failed in R20).
- *Reproduction:* the selection is identical to `MODELING_RESULTS.md` round 2
  (log loss 0.3137). Test AUC is 0.822 vs the documented 0.828 (this machine
  has 2025 test months only). Tier gains, the gain over baseline [0.115, 0.130],
  and the +0.061 leaky gap all match.
- *Analysis:* the top 10 selection settings lie within 0.0007 log loss. Month by
  month, the winner vs the runner-up is 0.00018 ± 0.00039, so the choice among them
  doesn't matter.
- *LLM test:* 0% unparsed replies; `gemma4:26b` takes 0.4–19 s per prediction
  depending on examples and thinking. The 6-flight AUCs are not meaningful.
- *New open item:* `09`'s report hard-codes "Mac Studio" in its timing note (Andrew).
- *Not yet run here:* three-class `04`/`05`, `06`, `07`, and the full LLM run.

### R24 — 2026-11-15 — Mark (with Claude) — exception handling across scripts 01–09
- *Why:* the first test run hit raw tracebacks (O3), and an audit found data gaps
  that passed silently.
- *What:* `src/utils/cli.py` adds `PipelineError` (an expected failure with a
  fix), `require(path, how)` and `run(main)`, which prints one line and exits 1;
  Ctrl+C exits 130; real bugs keep their traceback.
  - **02 (data):** a missing BTS month in the requested range, an unreadable file,
    a file from an older downloader (missing columns), a whole-file schema failure
    and a month with no weather match now **stop the run** with the download
    command. Before, they were skipped or produced null weather. Row-level
    failures still warn and drop (phase 6).
  - **04/05/07:** clear messages for a missing feature table, an empty month range,
    and missing `selection.json` or task entry (`load_selection`). `07` checks
    every input before writing (it left a partial `group_errors.csv`), and its
    `assert` became an explicit error. Ctrl+C in `04` reports saved fits.
  - **08/09:** `08` stops before LLM calls when the reference predictions are
    missing or misaligned (unless `--no-report`), passes on the report's exit
    status (a failed report used to exit 0), and forwards `--reference` to `09`.
    `09` checks its inputs before creating folders.
- *Correction:* the R20 finding that `08` didn't check for the reference was
  wrong. It warned but continued.
- *Verified by:* 89 tests pass (12 new). Each failure was triggered on this
  machine and gave a one-line message and exit 1. A normal `02` run produced an
  identical table.
- *Files:* `src/utils/cli.py`, `src/data_preparation/validated_raw.py`, `table.py`,
  `src/ml_model/folds.py`, `tasks.py`, `scripts/02`, `04`, `05`, `07`, `08`, `09`,
  `tests/test_failure_handling.py`, `observationTestRunReport.md`.

### R25 — 2026-11-17 — Mark (with Codex) — PR #7 results presentation review fixes
- *Scope:* follow-up to Xinran's `results/xinran` commit `3d85184` (PR #7), on
  `fix/xinran-results-review`. No changes to the Next.js application, exporter,
  generated data, model metrics or the existing metric-test tolerances.
- *Artifact availability:* checked local prepared-data metadata, predictions,
  fold metrics and dashboard exports; the trees of all fetched origin branches;
  GitHub releases; and GitHub Actions artifacts. Complete machine-readable
  20-month outputs were not found in those sources. The local binary results
  contain 42,547 flights from 2025-01 to 2025-12 (12 months); prepared inputs end
  at 2025-12, and there is no local MLP or multiclass output directory. The
  checked-in modelling report describes the 2025-01 to 2026-08 study with 70,055
  flights, but does not substitute for its unavailable prediction artifacts.
- *Fix 1 — consistent model comparisons:* compare baseline, LR and trees from
  the current export only, with the winning ROC-AUC derived from those values.
  Put the documented baseline/LR/three-seed-MLP/trees comparison in a separate
  historical table, using the report's rounded values and its own period,
  sample size and source. Never join it to the export just because dates or
  counts match. Historical monthly-win claims stay with that study. Also label
  the multiclass contribution's constant 0.995 correlation as historical rather
  than a measurement on the current export.
- *Fix 2 — LLM provenance:* give Andrew's R18–R19 experiment fixed 20-month
  metadata and its own 1,000/100/500-flight sample sizes. Do not relabel it using
  current export dates or compare its sampled scores to a different full cohort.
  Retain the exploratory warning about choosing the best setting on test data.
- *Fix 3 — horizontal chart tooltips:* both contributed horizontal charts now
  use `parsed.x` for ROC-AUC, rather than displaying category indices 0–3.
- *Fix 4 — visible uncertainty:* derive the LLM caption's 0.785 ROC-AUC and
  0.751–0.820 95% CI from its data fields. The interval stays visible in normal
  chart view and PDF; the caption no longer claims drawn error bars.
- *Fix 5 — regression coverage:* split the browser suite into a stable runtime
  configuration fixture and actual-team-lineup checks. Cover ordering, disabled
  originals, cohort separation even under matching 20-month metadata, an altered
  winner, fixed LLM provenance, real bar hover values, multiclass absence and a
  synthetic presence case, repeated rerenders, dark/light themes, Explore state,
  offline fallbacks, responsive layout and both PDF modes.
- *Verified:* metric parity tests pass (2/2); controlled runtime and team browser
  suites pass with no uncaught page errors. Chrome direct-file PDFs: main 15
  pages, main plus appendix 17, seven-minute main 9; the latter is a speaking-time
  estimate, not a page-count promise. Printed text confirms the LLM interval,
  historical labels/sample size, and main/appendix inclusion. Poppler renders
  were visually reviewed for readable charts, captions and natural multi-page
  flow. SHA-256 checks confirm generated exports, exporter, dashboard metrics and
  their existing test unchanged; `git diff --check` passes.
- *Known pre-existing failure:* `cd UI && npm test` still passes 2 tests and
  fails the same rounded-probability check: `lr__t4_LEAKY` log loss
  0.313345932387803 versus Python 0.3104346241, tolerance 0.0002. No tolerance
  was loosened. Synthetic multiclass/cohort fixtures verify UI behavior only;
  they do not validate scientific results.
- *Files:* `UI/presentation/contributions/xinran-results.js` and `.css`,
  `UI/presentation/tests/browser.cjs`, `runtime-browser.cjs`,
  `fixtures/runtime.html`, `UI/presentation/RESULTS_REVIEW.md`, and UI guides.
- *Next step:* obtain the original complete 20-month artifacts from the team,
  verify flight/outcome/fold/protocol alignment (including the MLP seed ensemble),
  then regenerate exports from that run. This change does not fabricate missing
  months or claim the historical study was rerun locally.

### R26 — 2026-11-17 — Mark (with Codex, then Claude) — one verified 20-month test cohort

- *Why:* the PR #7 review (R25) found the presentation compared models from
  different test samples (12-month export vs the documented 20-month study).
  Instead of labelling them apart, every model was re-run on one cohort.
- *Data:* downloads and preparation extended to 2026-08 (154,827 departures);
  settings re-selected on 2024 only.
- *Cohort checks:* stable flight IDs (`src/ml_model/cohort.py`); each result
  family records a fingerprint of flight IDs, dates and observed delays.
  Exports refuse missing months, different flights or changed outcomes.
- *Results (2025-01 to 2026-08, 70,055 flights, ROC-AUC, late ≥ 15 min):*
  baseline 0.708, logistic regression 0.792, MLP (3 seeds) 0.823, boosted
  trees 0.828. These reproduce MODELING_RESULTS.md, so the ML findings are unchanged.
- *LLM, full cohort:* `08_llm_icl.py --all-test-flights` scores Gemma 4 26B
  (no examples, thinking off; fixed in advance, informed by R19) on every test
  flight. Binary: **0.733 (0.727–0.739)**, 0.090–0.099 below trees, 0% unparsed.
  The R19 sample's 0.785 (0.751–0.820) for the same setting does not hold on the
  full set; the likely causes are choosing the setting on the sampled test flights and
  equal-per-month sampling. The 60+ min task is still running (ETA ~05:00 on 2026-11-18).
- *Export:* `10_export_dashboard.py --unified` keeps full probability precision,
  which fixes R25's known `lr__t4_LEAKY` log-loss parity failure without
  loosening tolerances. `11_sync_results.py` runs the pipeline resumably;
  `12_verify_results.py` signs off.
- *Interruption:* the Codex session ended mid-inference; the run resumed from
  1,961 saved replies (prompt fingerprint unchanged). See `results/synchronized/status.json`.
- *Commit:* `3519aad` on `fix/xinran-results-review`.

### R27 — 2026-11-17 — Mark (with Claude) — public, phone-friendly dashboard

- *Hosting:* Azure Static Web Apps (free tier), deployed from a laptop; the repo
  stays private. https://ashy-smoke-0a5d3e200.3.azurestaticapps.net
- *Aggregates only:* `10_export_dashboard.py --public` writes summaries plus
  `explore_slices.json` (47 one-filter slices). No per-flight file or flight
  IDs. `npm run build:public` fails if any flight-level data, flight IDs or local paths
  appear. Slice metrics match the browser's own calculations (`lib/slices.test.ts`).
- *Pages:* public Explore uses one filter at a time; the LLM page shows the
  full-cohort comparison with intervals ("pending" until each task completes);
  the leaky control is hidden in public Explore but kept in the Overview/Tiers tiles.
- *Phones:* two-row scrolling navigation, stacked metric lists instead of wide
  tables, short tier labels, narrower bar-label columns. Checked at 390 px on desktop
  and on a real phone.
- *QR:* `UI/presentation/assets/dashboard-qr.png`, also on the HTML deck's closing slide.
- *Commit:* `9fa24d2` on `feat/public-dashboard`.

### R28 — 2026-11-17 — Charlie Chan (Astro deck); Mark (with Claude) (integration) — Charlie's Astro deck adopted for submission

- *Credit:* the Astro presentation stack (`presentation/`: framework choice,
  slide design, the team/workstream/infrastructure/data-preparation/baselines/ML
  sections, chart rendering, Explore worker) is **Charlie Chan's work and
  contribution**. Commit `6c6b268` carries Charlie's deck unchanged and is
  authored by Charlie; the integration below is in separate commits.
- *Decision:* submit Charlie's Astro deck (PR #9, `presentation/`); the HTML
  deck (`UI/presentation/`) stays as the fallback. PR #9 itself was not merged:
  it also swapped the baseline model, kept sampled LLM numbers and committed
  per-flight data.
- *Ported:* the `presentation/` folder from `charlie/presentation` only. Not
  ported: the change to `src/ml_model/baselines.py`, `05_evaluate.py` and their
  tests (flight-number baseline). The proposal specifies hour × carrier;
  flight-number scored 0.635 vs 0.708 on the same 70,055 flights.
- *Checked:* every ML number in the deck matches the R26 export (models, tiers,
  leaky 0.889, three-class lines, month by month).
- *LLM slide:* main chart and table now use the full cohort (Gemma 0.733,
  baseline 0.708, LR 0.792, trees 0.828, with intervals). The thinking-budget and
  60+ min LLM results remain, clearly labelled as an exploratory sample
  (100 / 500 flights) until the full 60+ min run completes.
- *Fixes:* the Baselines slide now explains hour × carrier (it described the
  flight-number method), and its LLM panel says examples are optional and the
  final setting uses none; horizontal-bar tooltips read `parsed.x` (they showed
  row indices, the R25 bug again); the "your-site.example" placeholder became the
  real dashboard QR and address.
- *Data hygiene:* `src/chart-data/flights.json` (70,055 rows) is gitignored and
  rebuilt locally with `npm run sync-data`; the broken `npm test` (missing
  `tests/parity.mjs`) was removed.
- *Verified:* `astro build` succeeds with no console errors; the full deck prints to
  a 20-page PDF.
- *Team decisions (2026-11-17):* the baseline stays hour × carrier. The
  submission is a PDF of this deck; the 60+ min full-cohort LLM result updates
  only the live dashboard, and the PDF keeps the exploratory label.
- *Commits:* `6c6b268` (Charlie's deck), `c24c2ca` (slide fixes, hosted mode),
  on `feat/astro-deck`.
- *Follow-ups:* generate `charts.json`/`time.json` and the slide numbers from
  the export, not by hand; restore browser checks.

### R29 — 2026-11-17 — Mark (with Claude) — presentation tab on the public site

- *What:* the dashboard nav has a **Presentation** tab serving Charlie's deck at
  `/presentation/`. `npm run build:public` builds the deck with
  `DECK_BASE=/presentation PUBLIC_DECK_HOSTED=1` (`UI/scripts/add-presentation.mjs`).
- *Data:* `charts.json` and `time.json` (aggregates) are deployed. The per-flight
  `flights.json` is **not**: the Azure site is public (anyone with the
  link), so the hosted deck hides the per-flight Explore filters and links to the
  dashboard's pre-computed Explore tab. The deck's per-flight file is stripped
  after the build, and `finish-public-build.mjs` refuses it; on the live site it returns 404.
- *Verified live:* 13 slides and 8 charts, both QR images load, the Explore link
  works, no console errors, desktop and 390 px phone. Site 2.04 MB.
- *Option if per-flight Explore must be hosted:* restrict `/presentation/*` with
  Static Web Apps authentication (invited team role) or a paid password-protected
  plan; not done.
- *Commit:* "Serve the presentation deck as a tab of the public dashboard" on `feat/astro-deck`.

### R30 — 2026-11-17 — Mark (with Claude) — deck QR codes, per-flight Explore online, wording fixes

- *Team decisions:* per-flight `flights.json` may be public (no flight IDs);
  the HTML deck stays as the fallback at `UI/presentation/`; PR route is our
  integrated branch → `feature/dashboard-html` → `main`, replacing PR #9;
  PRs go up after the 60+ min run completes. The team accepts the
  exploratory-sample disclaimer on the LLM slide.
- *Deck Explore online:* the hosted deck (`/presentation/`) keeps its
  interactive filters and ships its `flights.json` (date, hour, carrier,
  inbound status, weather, outcome, probabilities; no IDs). The dashboard's
  own Explore is unchanged (pre-computed slices). `finish-public-build.mjs`
  still refuses per-flight data outside the deck and any flight IDs; size cap
  14 MB (site 9.9 MB). `DECK_HOSTED_AGGREGATES=1` restores the
  aggregates-only deck (R29 behaviour).
- *QR codes (Charlie's floating panels):* bottom right → this presentation
  (`/presentation/`, new `presentation-qr.png`); bottom left → the
  interactive dashboard. Compact, wide desktop screens only (≥ 1400 px),
  hidden in print, so they no longer cover slide text.
- *Wording, sections 1–2 (no spelling errors found; no hidden characters):*
  title dash "— Group 17"; "Jan 2025 to Aug 2026" (was "Jan 25 to Aug 26",
  which reads as day numbers); the "Models compared" tile now names the MLP
  check and "a local LLM". The Datasets slide's runway and temperature claims
  were checked against `src/data_preparation/features.py`.
- *Verified live:* both QR links, deck filters (e.g. carrier WN), no console
  errors; `flights.json` 200 in the deck only. PDF (20 pages) refreshed for
  submission.
- *QR hover:* the "Full result dashboard" block's QR enlarges 2.6× on hover or
  keyboard focus (144 → 374 px) so the room can scan it; no effect in print;
  respects reduced-motion settings. The block now closes the deck (moved after
  "month by month"). The two corner QR panels also enlarge 3.5× on hover or focus,
  each from its own corner, staying on screen.
- *Credit:* the deck and its floating QR design remain Charlie Chan's work
  (R28); these are integration changes.

### R31 — 2026-11-18 — Mark (with Claude) — synchronized evaluation completed; final LLM results published

- *Completed:* `11_sync_results.py` finished every stage including
  `12_verify_results.py` at ~14:45. All trained models, the three-seed MLP and
  both Gemma tasks use the same **70,055 flights** (2025-01 to 2026-08).
  Cohort SHA-256: `1ee58b084c69bea6e86ae5b3f2135753e505f367395e7f3741d08e484939f3ee`.
  Python tests, browser metric parity, the HTML deck's browser/PDF checks and
  exact flight/outcome alignment passed.
- *Final LLM results (Gemma 4 26B, no examples, thinking off, 0% unparsed):*
  late ≥ 15 min ROC-AUC **0.733** (0.727–0.739); 60+ min **0.712**
  (0.703–0.721) vs boosted trees 0.833 (0.825–0.841), logistic regression
  0.805, baseline 0.688. The exploratory 500-flight figure (0.721, R19) was
  close; the 1,000-flight binary figure (0.785) was not.
- *Speed:* the 60+ min task runs at ~1 flight/s (42 output tokens per reply vs
  6 for binary). At 24,133 replies the run was stopped cleanly to test
  `OLLAMA_NUM_PARALLEL=4`: no gain (0.97 flights/s; the GPU was already
  saturated). 22/24 re-scored flights were identical (max probability difference
  0.02). The app's original server was restored and the run resumed from the saved
  replies; this is recorded in `results/synchronized/status.json`.
- *Published:* public export without `--allow-pending-llm` (refuses incomplete
  LLM tasks); the live dashboard's LLM page shows the 60+ min table. The submitted
  deck/PDF keeps its exploratory label (team decision, R30).
- *Tracked snapshot:* `docs/modeling/CURRENT_RESULTS.json` and `CURRENT_RESULTS.md`.
- *Integration:* merged with `feature/dashboard-html` (PR #8) keeping this
  branch's layout: Charlie's Astro deck owns `presentation/` (the direction of
  PR #9), and the HTML fallback deck stays in `UI/presentation/`. PR #8's move of
  the HTML deck, its toolbar removal and its README/docstring edits are superseded
  (`git merge -s ours`), because they apply to a deck that is now the fallback.

### R32 — 2026-12-04 — Mark (with Claude) — submission package (branch `feat/submission-package`)

- *Zip:* `scripts/make_submission.py` builds `dist/team17_submission.zip`
  (tracked code, README, `pyproject.toml`, `uv.lock`, `data/clean/`, small raw
  files, `llm/`), with a secret scan, path sanitising and the 500 MB check.
- *Reproduce:* `scripts/reproduce_results.py` refits every trained model from
  `data/clean/` and recomputes all LLM numbers from the logged calls (no
  download, API key or Ollama). Verified end to end: 84/84 reported numbers
  matched, figures byte-identical; the exploratory study's 8 quoted numbers
  also recompute exactly.
- *Raw data:* `data/raw/SHA256SUMS` for all 49 files; BTS (1.1 GB) is fetched
  by `01_download.py` (a re-download of 2023-01 was byte-identical). The model
  input moved from `data/processed/` to `data/clean/`.
- *LLM calls:* `llm/calls.jsonl` (140,110 full-cohort calls; replayed prompts
  12/12 identical token counts) and `llm/exploratory/` (Andrew Liao's 20,981
  calls; seeded sampling reproduces his test rows, replayed prompts 9/9
  identical token counts; 519 forced follow-ups not reconstructable). Labels are
  the observed BTS outcomes (team decision: sufficient as the check set).
- *Deck source:* the LLM slide's 60+ min bullet now uses the full-cohort
  result (Gemma 0.712 [0.703, 0.721] vs trees 0.833, baseline 0.688); the
  500-flight three-class sample (0.721) had no logged calls in the package.
  The submitted PDF is unchanged.
- *README:* "For graders" section; team table matches the report.
