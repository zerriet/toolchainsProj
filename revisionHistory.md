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
