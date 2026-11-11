# Full-period pipeline validation and modelling handoff

Observed run: 11 November 2026. **Ready for offline temporal modelling under the
availability assumptions below.** This report describes executed flight/weather
processing and validation, not a deployment or a completed 24-fold model study.

## Delivered data

| Check | Observed result |
|---|---:|
| Period | January 2023–December 2025, all 36 months |
| Nationwide source rows | 20,928,579 |
| BTS ZIP checksums matching teammate snapshot | 36/36 |
| Monthly departures/cancellations files | 72/72; consistent 111-column schema |
| PIT-touching study legs | 258,269 |
| PIT inbound arrival records | 129,132 |
| Operated PIT targets | 127,319 |
| Cancelled PIT departures retained separately | 1,818 |
| Cancellations that still have labels | 69 |
| Targets with departure delay ≥15 minutes | 20,436 (16.05%) |
| Missing operated target labels / missing target tails | 0 / 0 |
| Study schema | 66 columns; 26 default predictors |
| Covered reporting dates | 2023-01-01 through 2025-12-31 |

| Year | Operated departures | Cancellations | Delayed operated departures | Labelled cancellations |
|---|---:|---:|---:|---:|
| 2023 | 41565 | 565 | 6095 | 21 |
| 2024 | 43207 | 624 | 7075 | 14 |
| 2025 | 42547 | 629 | 7266 | 34 |

Use `data/study/clean/pit_departures.parquet` with its `manifest.json` and the
explicit allowlists in `study.evaluate.feature_sets()`. The monthly Parquet
files in `data/flights/processed/` are audit/source partitions, not a matrix of
approved predictors. All 18 shared BTS fields reconcile exactly between those
monthly partitions and the study legs/targets after documented type conversion.
No target rows were silently removed for missing feature values or clock audits.

## Weather coverage and conflict decision

| Year | Raw reports | Usable reports | UTC hours with a usable report | Hours without a report |
|---|---:|---:|---:|---:|
| 2023 | 10,233 | 10,231 | 8,758/8,760 | 2 |
| 2024 | 10,210 | 10,210 | 8,779/8,784 | 5 |
| 2025 | 10,421 | 10,421 | 8,759/8,760 | 1 |

There are **30,862 usable reports**, covering 26,296 of 26,304 UTC hours.
Despite eight report-hour gaps, **every one of the 127,319 targets matched an
eligible report** under the configured observation+10-minute lag and ≤180-minute
observation-age rule. The maximum matched observation age was 173 minutes.
An independent SQL latest-eligible-report calculation agreed for every target.
Matching a report does not mean every measurement in it is populated.

The initial strict weather run stopped at **2023-10-17 17:55 UTC**: two reports
had conflicting wind/measurement values. Both raw rows remain in the acquired
CSV. Production acquisition/loading now explicitly exports conflicting reports
and excludes **all reports at that timestamp** from eligible weather, using an
earlier report where valid. No arbitrary first report or measurement merge was
used. 2024 and 2025 had no conflicting timestamps. Strict normalization without
an explicit quarantine-report path still raises on conflicts.

Annual `.conflicts.csv` files accompany the weather acquisitions; the combined
report is `results/study/weather_conflicts.csv`. The raw weather hashes are
locally recorded acquisition identities, not upstream authenticity guarantees.

## Missing features and arrival-clock audits

| Default feature | Missing target rows | Share |
|---|---:|---:|
| `pit_mean_delay_departed` | 29,646 | 23.28% |
| `pit_frac_late_departed` | 29,646 | 23.28% |
| `wx_sknt` | 8 | 0.01% |
| `wx_gust_filled` | 8 | 0.01% |
| `wx_snow` | 106,172 | 83.39% |
| `wx_thunder` | 106,172 | 83.39% |
| `wx_rain` | 106,172 | 83.39% |
| `wx_fog_mist` | 106,172 | 83.39% |

All other default features are populated. No default predictor is entirely
missing across the study. Detailed month-by-feature counts are in
`results/study/feature_missingness_monthly.csv`.

The PIT delay averages/fractions are undefined without contributing earlier
recorded gate departures. Four weather-code flags preserve null for missing
`wxcodes`; the high missing share is **missing code-field data, not missing
weather-report joins**, and must not be described as known absence of the
phenomenon. Source-specific interpretation of blank codes remains a modelling
review item; no silent zero fill was introduced. LR fits missing-data treatment
on training folds; HGB handles numeric missingness. Targets are never imputed.

There are **17 scheduled-arrival clock inconsistencies** across all PIT-touching
legs, including **12 operated target rows**. Those rows are retained, their
reconstructed scheduled/actual arrival is null, and they cannot supply inbound
arrival candidates. There are 9,951 targets without an inbound
match (7.82%); this includes lookback,
rotation and history-boundary limits, not proof of no physical inbound aircraft.

## Executed gates and model integration check

- All 36 input archives match recorded BTS checksums; stage input/output hashes
  and nested weather acquisition hashes were checked.
- Monthly source fields, counts, schemas, eligibility and label/delay agreement
  reconcile with study outputs; Pandera leg/target gates pass.
- Independent raw-data audit: **20/20 cases ×37 fields, zero mismatches**, with
  raw-label checks also passing.
- Full current suite: **52 tests passed**, including a regression ensuring every
  report at a conflicting timestamp is quarantined only through the explicit path.
- Training on 2023 and testing January 2024 completed for the baseline, LR and
  HGB across three default cumulative tiers: **3,175 test flights, seven finite
  probability-output columns**, local MLflow records and provenance.

The following are **January 2024 execution-check metrics only**. They are not
pooled 2024–2025 results, a basis for selecting the final model, or proof of
improvement across the study. The smoke run used 50 day-bootstrap draws; the
standard evaluator defaults to 300. Average precision is labelled `pr_auc` in CSV.

| Model | ROC-AUC | Average precision | Brier |
|---|---:|---:|---:|
| `baseline` | 0.6861 | 0.2625 | 0.1244 |
| `lr__t1_schedule` | 0.6925 | 0.2649 | 0.1243 |
| `hgb__t1_schedule` | 0.6457 | 0.2314 | 0.1287 |
| `lr__t2_pit_today` | 0.7314 | 0.3276 | 0.1198 |
| `hgb__t2_pit_today` | 0.7284 | 0.3400 | 0.1193 |
| `lr__t4_weather_without_inbound` | 0.7280 | 0.3215 | 0.1203 |
| `hgb__t4_weather_without_inbound` | 0.7033 | 0.2851 | 0.1243 |

## Modelling handoff and remaining limits

1. Review the [variable dictionary](variableDictionary.md) and use only the
   explicit feature list. Keep the 127,319 valid target rows and documented nulls.
2. Default models use schedule + prior PIT gate events + weather. Inbound remains
   opt-in because BTS records final tails, not assignments known at T−2h.
3. Weather's ten-minute lag is assumed. BTS event/schedule archive times do not
   independently establish historical publication or schedule-vintage availability.
   No pre-period buffer is automatically loaded.
4. Review the missing weather-code semantics and the 17 arrival audits. Those
   limitations are recorded, not silently repaired or removed from the population.
5. Run all 24 proposed test months before reporting final research conclusions.
   A full-period data run does not mean a full-period model evaluation was run.

## Evidence and reproduction

Generated evidence is local and Git-ignored under `results/study/`; this Markdown
summary and code are shareable through Git. Preserve/copy the data and evidence
alongside a handoff, or regenerate them. No commit/push was performed.

| Artifact | Purpose |
|---|---|
| `readiness.json`, `readiness_manifest.json` | Measured totals, assumptions, checks and output hashes |
| `coverage_monthly.csv` | All 36 months and cancellation/target/label counts |
| `feature_missingness_monthly.csv` | 36 ×26 predictor completeness rows |
| `weather_conflicts.csv`, `weather_conflicts_YEAR.csv` | Quarantined timestamp evidence |
| `hand_check.csv`, `hand_check.md`, `hand_check_flights.csv` | Independent 20-case recomputation and traces |
| `first_fold/` | Predictions, metrics, reliability plot, manifests and local MLflow for the one-fold check |
| `acquisition.log`, `monthly_pipeline.log`, `feature_pipeline.log`, `independent_audit.log`, `tests.log` | Execution logs |
| [`scripts/check_modelling_readiness.py`](scripts/check_modelling_readiness.py), `readiness.log` | Repository audit script and local output; checks assume the full period, completed independent audit and first-fold artifacts |

Run from the repository root:

```bash
uv run python -m toolchainproj.study.download
uv run python -m toolchainproj.main
uv run python -m toolchainproj.study.pipeline
uv run python -m toolchainproj.study.hand_check
uv run python -m toolchainproj.study.evaluate --folds 1 --n-boot 50 --output-dir results/study/first_fold
uv run python scripts/check_modelling_readiness.py
uv run python -m unittest discover -s tests -v
```

The readiness script, package CLIs and tests are repository source. The audit
script expects the preceding full-period artifacts, independent audit and first
fold to exist; it stops on failed assertions rather than silently accepting a
partial handoff. OpenAI Codex assisted execution, conflict handling,
validation, and this report. These results supersede earlier January-only status
statements in the project documentation.
