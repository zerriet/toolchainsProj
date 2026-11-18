# Modelling: method, results and how to reproduce them

> Historical report. The synchronized workflow in `scripts/11_sync_results.py`
> regenerates current scores on one verified flight cohort. Its tracked
> `docs/modeling/CURRENT_RESULTS.json` records whether full-cohort LLM inference
> is still pending; `CURRENT_RESULTS.md` is written only after final verification.
> Do not combine these historical rounded values with new exported scores.

Author: Xinran Li. Branch `modeling/xinran`, built on `mark/charlie-revision`
(the data pipeline that writes `data/processed/pit_departures.parquet`).

**Question.** Two hours before a scheduled PIT departure, how likely is the
flight to leave late, and how much does each tier of information add?

**Answer in one paragraph.** Boosted trees using all four honest tiers reach
ROC-AUC **0.828** for "departs 15+ min late", against **0.708** for the
hour × carrier baseline. The model beats the baseline in all 20 test months,
and its probabilities are calibrated. Almost all of the gain comes from the
inbound aircraft. Shuffling that tier costs 0.18 AUC; shuffling weather
costs 0.007. A three-class model (under 15 / 15–59 / 60+ min) gives the same
ranking for "15+ min" and adds a usable estimate of 60+ min delays: AUC 0.833
and PR-AUC 0.46, against a 6.9% base rate. The model is weakest for
departures before 09:00 and for flights whose aircraft is already at PIT at
the cutoff. Those flights are rarely late, and BTS publishes no crew or
maintenance data that would separate the ones that are.

---

## 1. Setup

| Item | Choice |
|---|---|
| Rows | 154,827 operated PIT departures, 2023-01 to 2026-08 (cancelled flights are not targets) |
| Prediction time | Cutoff = scheduled departure − 2 h. Real-time data is used only if it was published 10 min before the cutoff; weather at most 180 min old |
| Targets | **Binary:** departure delay ≥ 15 min (18.0% of test flights). **Three-class:** under 15 / 15–59 / 60+ min (82.0% / 11.1% / 6.9%) |
| Feature tiers (cumulative) | t1 schedule → t2 PIT today → t3 inbound aircraft → t4 weather; plus a deliberately **leaky** set that ignores the cutoff, used only as a control |
| Models | Hour × carrier baseline; logistic regression (one-hot, median impute + missing indicator, scaling); `HistGradientBoostingClassifier` (native categories, no class weights) |
| Evaluation | Rolling-origin monthly folds with an expanding window (Lecture 8). Training rows are kept only if their label was known before the first cutoff of the test month |
| Selection vs test | Settings chosen on the 12 months of **2024** only. Test = **2025-01 to 2026-08** (20 months, 70,055 flights) |
| Uncertainty | Month-to-month SD, plus a 95% day-level bootstrap interval for the gain over the baseline (flights on one day are not independent) |
| Metrics | Binary: ROC-AUC, PR-AUC, Brier, log loss. Three-class: log loss, multiclass Brier, one-vs-rest AUC / PR-AUC, and P(≥15) = P(15–59) + P(60+) |

All preprocessing sits inside the sklearn pipeline, so it is fitted on each
fold's training rows only.

## 2. Hyperparameter selection (2024 only)

Criterion: mean monthly log loss over the 12 selection months, with all four
tiers.

| Round | HGB grid | Chosen, binary | Chosen, three-class |
|---|---|---|---|
| 1 | lr {0.05, 0.1} × leaves {15, 31, 63} × min leaf {50, 200}, 300 trees | lr 0.05, 15 leaves, min leaf 200, 300 trees (log loss 0.3142) | lr 0.05, 15 leaves, min leaf 50, 300 trees (0.4102) |
| 2 | lr {0.02, 0.05} × leaves {7, 15, 31} × min leaf {50, 200} × trees {100…1000} | lr 0.02, 31 leaves, min leaf 200, 300 trees (**0.3137**) | lr 0.02, 15 leaves, min leaf 200, 200 trees (**0.4051**) |

Round 1 chose the lowest learning rate and the smallest trees, both on the
edge of its grid, so round 2 widened the grid past that edge. Learning rate
0.1 had lost all 12 round-1 comparisons, so it was dropped. The number of
trees is read from the stages of a single 1,000-tree fit, which is exact
without early stopping or subsampling. LR tried C ∈ {0.01, 0.1, 1}; C barely
matters (log loss 0.3576 to 0.3584).

What round 2 changed:

- **Binary:** the top four settings lie within 0.0004 log loss of each other,
  while the month-to-month SD is 0.05, so the optimum is flat. Test results
  are unchanged.
- **Three-class:** with 300 trees, round 1 slightly overfit. Round 2 is
  1.2% better on the 2024 log loss.

**Disclosure:** the test months were scored after both rounds. Round 2 was
chosen on 2024 alone.

- For the headline model (HGB, all four tiers), every pooled test metric
  moved by at most 0.003 between rounds.
- Across all models and subsets, the largest change was 0.011 (the
  before-09:00 AUC of a schedule-only model).

Round-1 outputs are kept under `results/round1/`.

## 3. Results on the test months (round 2)

### 3.1 Binary: delay ≥ 15 min

| Model | ROC-AUC | PR-AUC | Brier | Log loss | AUC before 09:00 | AUC after 09:00 | Gain in AUC over baseline (95% CI) |
|---|---|---|---|---|---|---|---|
| Hour × carrier baseline | 0.708 | 0.323 | 0.136 | 0.438 | 0.574 | 0.644 | — |
| LR, t1 schedule | 0.712 | 0.345 | 0.135 | 0.431 | 0.578 | 0.655 | |
| HGB, t1 schedule | 0.720 | 0.363 | 0.134 | 0.428 | 0.596 | 0.664 | [0.008, 0.015] |
| LR, + t2 PIT today | 0.733 | 0.386 | 0.131 | 0.419 | 0.582 | 0.689 | |
| HGB, + t2 PIT today | 0.739 | 0.397 | 0.130 | 0.417 | 0.600 | 0.696 | [0.025, 0.035] |
| LR, + t3 inbound | 0.791 | 0.506 | 0.117 | 0.382 | 0.624 | 0.786 | |
| HGB, + t3 inbound | 0.824 | 0.644 | 0.100 | 0.338 | 0.632 | 0.833 | [0.110, 0.121] |
| LR, + t4 weather | 0.793 | 0.507 | 0.117 | 0.381 | 0.629 | 0.786 | [0.079, 0.089] |
| **HGB, + t4 weather** | **0.828** | **0.648** | **0.099** | **0.335** | **0.647** | **0.836** | **[0.115, 0.125]** |
| *LR, leaky control* | *0.857* | *0.699* | *0.091* | *0.316* | *0.679* | *0.879* | |
| *HGB, leaky control* | *0.889* | *0.793* | *0.071* | *0.252* | *0.701* | *0.915* | |

The before/after-09:00 columns are AUCs within each subset, so they are
lower than the pooled AUC, which also benefits from separating morning flights
from evening ones.

![ROC-AUC by tier](figures/binary_auc_by_tier.png)

- **The inbound tier carries the model:** it adds 0.085 AUC. Schedule adds
  0.011, PIT today 0.019, and weather 0.004.
- **Boosted trees beat LR by about 0.035 AUC once the inbound and weather
  tiers are in.** Those effects are non-linear, for example a threshold on
  how far the inbound is behind. LR's C hardly matters, so the gap comes from
  the model form, not from tuning.
- **The leaky control scores 0.889.** The gap to 0.828 shows how much a
  cutoff leak would inflate the result, and that our features respect the
  cutoff.

![Reliability](figures/binary_reliability.png)

Probabilities are calibrated: the reliability curve lies on the diagonal.

![AUC by month](figures/binary_auc_by_month.png)

**Stability:**

- HGB beats the baseline in **20 / 20** test months.
- Its monthly AUC ranges from 0.773 to 0.854, with SD 0.019.
- The monthly gain over the baseline ranges from 0.088 to 0.166.

![Morning vs later](figures/binary_morning.png)

### 3.2 Three classes: under 15 / 15–59 / 60+ min

| Model | Log loss | Brier | AUC, P(≥15) | AUC, 15–59 | AUC, 60+ | PR-AUC, 15–59 | PR-AUC, 60+ | Log-loss gain over baseline (95% CI) |
|---|---|---|---|---|---|---|---|---|
| Baseline | 0.563 | 0.293 | 0.708 | 0.698 | 0.688 | 0.209 | 0.130 | — |
| HGB, t1 | 0.543 | 0.288 | 0.720 | 0.706 | 0.706 | 0.224 | 0.177 | [−0.024, −0.016] |
| HGB, + t2 | 0.532 | 0.282 | 0.740 | 0.718 | 0.733 | 0.236 | 0.207 | [−0.037, −0.026] |
| HGB, + t3 | 0.441 | 0.229 | 0.825 | 0.793 | 0.828 | 0.416 | 0.460 | [−0.129, −0.115] |
| LR, + t4 | 0.492 | 0.261 | 0.792 | 0.752 | 0.805 | 0.264 | 0.323 | [−0.077, −0.064] |
| **HGB, + t4** | **0.439** | **0.228** | **0.828** | **0.795** | **0.833** | **0.416** | **0.462** | **[−0.131, −0.117]** |
| *HGB, leaky control* | *0.326* | *0.162* | *0.889* | *0.871* | *0.893* | *0.655* | *0.691* | |

![Three-class AUC by tier](figures/multiclass_auc_by_tier.png)
![Three-class reliability](figures/multiclass_reliability.png)

**Consistency with the binary model.** P(15–59) + P(60+) from the
three-class model matches the binary model's P(≥15):

- correlation 0.995
- mean absolute difference 0.013
- same AUC (0.828)

The three-class model therefore loses nothing on the binary question and adds
the 60+ min estimate.

![Binary vs three-class](figures/binary_vs_multiclass.png)

### 3.3 Linear vs nonlinear: adding a small neural network

After the main models were frozen, `scripts/08_mlp.py` added a second
nonlinear model family. It answers whether the gain over logistic regression
comes from nonlinearity in general or from trees in particular.

- **Model.** A small MLP (scikit-learn `MLPClassifier`: ReLU, Adam, early
  stopping on a random 10% of the training rows) on exactly the same encoded
  inputs as logistic regression. Binary task, all four tiers.
- **Selection, on 2024 only.** Hidden layers {(64), (128, 64)} × L2 alpha
  {1e-4, 1e-3}, chosen by mean monthly log loss. Result: one layer of 64
  units, alpha 1e-4. The two-layer net overfit.

2024 selection log loss: trees 0.314, MLP 0.326, LR 0.358.

**Test months**, scored once with three random seeds:

| Model | ROC-AUC | Brier | Log loss | AUC before 09:00 |
|---|---|---|---|---|
| Logistic regression (linear) | 0.793 | 0.117 | 0.381 | 0.629 |
| MLP, single seed (nonlinear) | 0.819–0.821 | 0.102 | 0.344–0.347 | 0.630–0.634 |
| MLP, 3 seeds averaged | 0.823 | 0.101 | 0.342 | 0.639 |
| **Boosted trees (nonlinear)** | **0.828** | **0.099** | **0.335** | **0.647** |

![Partial dependence: LR, MLP, trees](figures/mlp_partial_dependence.png)

- **Nonlinearity is the gain.** The averaged MLP beats LR by 0.031 AUC
  (day-bootstrap 95% CI [0.027, 0.034]), in all 20 test months.
- **Trees still win.** They beat the averaged MLP by 0.005 AUC (CI
  [0.003, 0.007]), in 19 of 20 months, and a single MLP by about 0.008.
  A single network's AUC moves by 0.002 across seeds; the trees are
  deterministic.
- **Same pattern, different shape.** Both nonlinear models learn the steep
  rise in risk as the inbound delay grows to about 50 min. The trees then stay
  flat (piecewise constant); the MLP keeps extrapolating upward (66% at
  180 min).

**Disclosure:** a smoke test while writing the script scored one test month
(2025-06). The grid had been fixed beforehand and was not changed.

## 4. Where the skill comes from: permutation importance

Binary HGB with all four tiers is refit on every test month exactly as in
`05_evaluate.py`; the refit AUC is 0.8281, the same as the saved predictions.
Then one tier, or one feature, is shuffled within each test month, five
repeats each. A whole tier is shuffled with a single permutation, so features
inside a tier stay consistent with each other.

| Shuffled tier | AUC lost | Log-loss rise | Months hurt |
|---|---|---|---|
| Inbound aircraft | **0.183** | 0.192 | 20 / 20 |
| Schedule | 0.028 | 0.021 | 20 / 20 |
| PIT today | 0.027 | 0.018 | 20 / 20 |
| Weather | 0.007 | 0.004 | 18 / 20 |

![Tier importance](figures/analysis_tier_importance.png)
![Feature importance](figures/analysis_feature_importance.png)

**Top single features:**

| Feature | AUC lost |
|---|---|
| `in_known_delay_min` | 0.124 |
| `in_status` | 0.027 |
| `in_sched_turnaround_min` | 0.026 |
| `Dest` | 0.010 |
| `sched_hour_local` | 0.008 |

Weather matters little given the other tiers, most likely because its effect
already shows up in the inbound delay and in PIT's delays earlier that day.

## 5. Where it fails: errors by group

Binary HGB with all four tiers, test months. "Gain" is the 95% day-bootstrap
interval for the AUC gain over the baseline.

| Group | Flights | Late rate | Mean predicted | AUC baseline | AUC HGB | Gain (95% CI) |
|---|---|---|---|---|---|---|
| Inbound airborne at cutoff | 31,964 | 17.0% | 16.4% | 0.661 | 0.806 | [0.138, 0.154] |
| Inbound overdue | 6,012 | 60.0% | 56.1% | 0.636 | 0.825 | [0.174, 0.204] |
| **Inbound already arrived** | 21,677 | 6.1% | 6.1% | 0.582 | **0.626** | [0.026, 0.062] |
| Inbound not yet due | 5,416 | 25.8% | 22.3% | 0.638 | 0.699 | [0.048, 0.073] |
| No inbound leg | 4,986 | 17.0% | 14.3% | 0.687 | 0.725 | [0.017, 0.056] |
| **Departs before 09:00** | 24,811 | 6.9% | 7.0% | 0.574 | **0.647** | [0.055, 0.093] |
| Departs 09–11 | 11,072 | 12.6% | 11.3% | 0.557 | 0.777 | [0.202, 0.237] |
| Departs 12–16 | 17,259 | 23.2% | 20.8% | 0.587 | 0.821 | [0.222, 0.246] |
| Departs 17 and later | 16,913 | 32.5% | 31.4% | 0.586 | 0.842 | [0.247, 0.267] |
| Rain, snow, storm or fog at cutoff | 12,921 | 20.0% | 18.5% | 0.706 | 0.817 | [0.099, 0.125] |
| None of those | 57,134 | 17.5% | 16.6% | 0.711 | 0.830 | [0.113, 0.125] |

By carrier, HGB AUC ranges from 0.79 (YX, UA) to 0.85 (WN, AA). The full
table is in `results/analysis/group_errors.csv`.

![Groups](figures/analysis_groups.png)

- The model is strongest when the inbound aircraft is already behind:
  overdue (60% late, AUC 0.83) or still in the air (AUC 0.81).
- It is weakest when the aircraft is already at PIT (AUC 0.63) and for early
  departures (AUC 0.65). These overlap, because the first wave usually
  overnights at PIT. Their delays come from crew, maintenance or ground
  handling, which BTS does not publish in real time.
- These hard groups are rarely late (6–7%), and their probabilities stay
  calibrated (6.1% predicted vs 6.1% observed). The model correctly says
  "probably on time"; it just cannot rank the few exceptions.
- For 60+ min delays the pattern is the same:
  - overdue inbound: AUC 0.81
  - arrived inbound: AUC 0.63
  - departures before 09:00: AUC 0.68

  See `results/analysis/group_errors_multiclass.csv`.
- Every group gains over the baseline, and bad weather does not break the
  model.

## 6. Limitations

- **Single airport.** PIT only. Training on all airports was tried earlier
  and gave a flat AUC (0.827 vs 0.824).
- **No diverted status.** The inbound status has no "diverted" state, and
  weather comes from the PIT station only.
- **No real-time ops data.** Without crew, maintenance or ATC programme data,
  early and already-arrived flights stay hard to rank.
- **Test months seen twice.** See the disclosure in Section 2.

## 7. How to reproduce

Requirements: [uv](https://docs.astral.sh/uv/), Python 3.13 (uv installs it),
about 15 GB RAM. Everything runs on CPU. The timings below are from a 4-vCPU
machine (AWS g4dn.xlarge) with `--jobs 2`, measured before the threading fix
(revisionHistory.md, R21–R22). Workers and threads are now sized to the machine
automatically; `--jobs` overrides it. On an 18-core laptop the binary part of
`04_select.py` takes about 3 min.
`04_select.py --task binary` runs one task, and an interrupted run resumes
from `results/selection_progress.jsonl`.

```bash
uv sync --locked
uv run pytest -q                                            # 60 tests

# Data (data team's pipeline): BTS + ASOS download, then the PIT table
uv run python scripts/01_download.py --start 2023-01 --end 2026-08
uv run python scripts/02_prepare_data.py --start 2023-01 --end 2026-08

# Modelling
uv run python scripts/04_select.py --jobs 2                  # ~58 min: 2024 selection -> results/selection.json
uv run python scripts/05_evaluate.py --task binary --jobs 2      # ~10 min (+ bootstrap)
uv run python scripts/05_evaluate.py --task multiclass --jobs 2  # ~15 min (+ bootstrap)
uv run python scripts/06_figures.py                          # results/figures/*.png
uv run python scripts/07_analysis.py                         # ~6 min: importance + group errors
uv run python scripts/08_mlp.py                              # ~10 min: small MLP vs LR and trees
```

Every step is deterministic (`random_state=0`, fixed bootstrap seed), so a
rerun on the same data gives the same numbers. Each `05_evaluate.py` run logs
one MLflow run per model to `mlflow.db`, tagged with the hash of the data
manifest:

```bash
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db
```

### Outputs (`results/` is git-ignored)

| File | Content |
|---|---|
| `results/selection.json`, `selection.csv`, `selection_folds.csv` | Chosen settings, and every candidate's 2024 scores |
| `results/<task>/summary.csv` | One row per model: pooled metrics, before/after-09:00 split, fold SD, bootstrap CIs |
| `results/<task>/fold_metrics.csv` | Metrics per test month and model |
| `results/<task>/predictions.parquet` | Every test flight's class probabilities from every model (`<model>__p<class>`) |
| `results/analysis/*.csv` | Permutation importance and group errors |
| `results/mlp/*` | MLP selection, test summary, monthly AUC, predictions, partial dependence |
| `results/figures/*.png` | All figures; copies are in `docs/modeling/figures/` |
| `results/round1/` | Round-1 selection and test outputs, kept for the record |

### Code map

| Path | Role |
|---|---|
| `src/ml_model/tasks.py` | Labels: binary ≥ 15 min, three classes with edges 15 and 60 |
| `src/ml_model/folds.py` | Loads the table with stable categories; rolling monthly folds with the label-known boundary |
| `src/ml_model/baselines.py` | Hour × carrier baseline, with fallback to carrier, then overall |
| `src/ml_model/models.py` | LR, MLP and HGB pipelines (LR and MLP share one encoder) |
| `src/ml_model/metrics.py` | Binary and three-class scores; day-level bootstrap |
| `scripts/04_select.py` | 2024 selection |
| `scripts/05_evaluate.py` | One-time test scoring, predictions, MLflow |
| `scripts/06_figures.py` | Result figures |
| `scripts/07_analysis.py` | Permutation importance and group errors |
| `scripts/08_mlp.py` | Small MLP: 2024 selection, test scoring with three seeds, comparison with LR and trees |
| `tests/test_ml_model.py` | Label edges, fold boundary, baseline fallback, three-class metrics |

## 8. Continuing from here

- **Freeze the test set.** Compare any new idea (model, feature, setting) on
  2024 with `04_select.py`, decide, then score the test months once and record
  the round.
- **Adding a model:** add a `make_*` builder in `src/ml_model/models.py`, add
  it to the grids in `04_select.py`, and to `run_fold` in `05_evaluate.py`.
  Candidates: LightGBM or CatBoost as a cross-check; monotonic constraints on
  the inbound delay; an ordinal model for the three classes.
- **Most promising features** (not done yet, chosen on 2024):
  - the carrier's nationwide share of late departures before the cutoff
  - the delay at the inbound's origin airport
  - the aircraft's last arrival the previous evening, for early flights
