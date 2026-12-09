# PR #7 results review follow-up

This records the initial R25 fix. The subsequent synchronized-run work (R26)
replaces the historical fallback with verified generated results. Current
contributions no longer embed historical MLP/LLM score constants; full-cohort
LLM metrics remain pending until inference finishes. See the root README
section "One synchronized evaluation cohort" and `results/synchronized/status.json`.
The tracked `docs/modeling/CURRENT_RESULTS.json` explicitly records completion.

This follow-up is based on `results/xinran` at `3d85184` (the head of PR #7).
It fixes the five reviewed presentation issues without changing the exporter,
model calculations, generated data or Next.js application.

## Availability of the complete 20-month study

Checked on 2026-11-17:

| Source checked | Finding |
| --- | --- |
| `data/processed/manifest.json` | Prepared input ends at 2025-12. |
| `results/binary/predictions.parquet` | 42,547 flights; January–December 2025; 12 test months. |
| `results/binary/fold_metrics.csv` | The same 12 months for all exported models. |
| `UI/public/data/meta.json` | 42,547 flights, 12 months, 2025-01 to 2025-12. |
| Local `results/mlp/` and `results/multiclass/` | Neither directory exists. |
| Local `results/llm/run_config.json` | Separate local 12-month run; not Andrew's historical 20-month study. |
| Tracked trees of every fetched origin branch | No prediction, fold-metric or summary result artifacts. |
| GitHub releases and Actions artifacts | No releases or uploaded Actions artifacts available. |
| `docs/modeling/MODELING_RESULTS.md` | Documents the historical 20-month evaluation: 70,055 test flights, 2025-01 to 2026-08. |
| `revisionHistory.md` R18–R19 | Documents Andrew's historical sampled LLM experiment. |

The report is available, but complete machine-readable 20-month predictions and
MLP outputs were not found in these sources. They may still exist on another
teammate's machine. This follow-up does not claim to have reproduced that study,
extend the current data range, or regenerate its exports.

To replace the fallback later, obtain the original predictions, fold metrics,
summaries, selected settings, and cohort/protocol provenance for all compared
models. Verify flight identity and outcome alignment, cutoff and task, folds,
and the MLP's three-seed prediction averaging. Matching dates or row counts
alone is insufficient. Then regenerate the export from that verified run.

## Changes addressing the five findings

1. **Model cohorts:** the current chart and table include only baseline, LR and
   boosted trees from the exported summary. The title and conclusion derive the
   winning ROC-AUC from those rows. A separate historical table transcribes the
   report's rounded baseline/LR/MLP/trees ROC-AUC and Brier values, with its own
   20-month period, 70,055-flight sample and source. The MLP PR-AUC and extra
   precision from the unavailable CSV are not claimed. Historical monthly-win
   statements stay with that table. Historical values are never automatically
   joined into the export, including when its dates/count happen to match.
2. **LLM provenance:** its fixed metadata identifies the historical 20-month
   experiment and its 1,000/100/500-flight samples. Export metadata no longer
   relabels it. The exploratory model-selection warning remains visible, and
   comparisons against current full-cohort scores were removed.
3. **Horizontal tooltips:** a contribution-local helper reads `parsed.x` for
   both horizontal bar charts. Shared chart behavior for other sections is
   unchanged.
4. **Printed uncertainty:** the LLM caption derives the ROC-AUC and CI from
   its data fields and visibly states 0.785 and 0.751–0.820. It does not claim
   that error bars are drawn. The caption remains visible in chart mode and PDF.
5. **Regression coverage:** `browser.cjs` runs a controlled runtime suite and
   the actual team configuration separately. Runtime tests no longer depend on
   the enabled lineup. Team tests check ordering, disabled originals, displayed
   cohorts, changed winners, immutable historical provenance under 12/20-month
   metadata, actual hover values, multiclass absence/presence, themes, cleanup,
   filters, offline tables, responsive layout and PDF output.

The multiclass contribution also labels its constant 0.995 correlation as a
historical report result, instead of presenting it as measured on a new export.

## Verification

Run from the repository root with Node 26, generated dashboard inputs, Playwright,
installed Google Chrome, and Poppler's `pdftotext`:

```sh
node --test UI/presentation/tests/metrics.test.cjs
node UI/presentation/tests/browser.cjs /tmp/xinran-results-verification
# Optional: just the stable runtime fixture
node UI/presentation/tests/runtime-browser.cjs /tmp/presentation-runtime
# Existing dashboard check (known failure described below)
(cd UI && npm test)
```

The runtime fixture opens from disk and overrides only its test configuration;
it loads the same production runtime, helpers, sections and example contribution.
The team suite opens the real `UI/index.html`. Synthetic cohort and multiclass
variants are injected into individual browser contexts only; disk exports are
never rewritten. Synthetic values are UI fixtures, not scientific evidence.

For the final results and print review, see the R25 entry in `revisionHistory.md`.
The pre-existing rounded-export failure remains: `lr__t4_LEAKY` log loss is
0.313345932387803 versus Python's 0.3104346241, beyond the unchanged 0.0002
tolerance. The parity test checks agreement with the unchanged browser metric
implementation; it does not conceal that separate failure.
