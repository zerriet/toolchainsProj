> The presentation now lives in top-level `presentation/`. Paths in the historical
> results below describe the original layout; current verification commands use
> the new location. Generated data is shared from `UI/public/data/`.

# Baseline and staged verification

Verified 2026-11-16 using Node 26.12.0, Playwright and installed Google Chrome
157 on macOS. All browser visits used `file:///…/UI/index.html`; no web server
or Next.js process was used. The pre-existing untracked Next build outputs,
node_modules and next-env.d.ts were left alone.

## Baseline, before extraction

Read `UI/AGENTS.md`, the full `UI/index.html`, `UI/README.md`, and
`scripts/10_export_dashboard.py`.

Original order and extracted ownership:

| Original ID | Current ID | Renderer file |
| --- | --- | --- |
| intro | problem | sections/problem.js |
| method | approach | sections/approach.js |
| considerations | considerations | sections/considerations.js |
| selection | selection | sections/selection.js |
| overview | overview | sections/overview.js |
| tiers | tiers | sections/tiers.js |
| over-time | over-time | sections/over-time.js |
| explore | explore | sections/explore.js |
| llm | llm | sections/llm.js |

Original shared infrastructure: format/model/tier helpers; scikit-learn-style
metrics; nice-axis helpers; DOM, tile, notice, legend, table and select builders;
chart card/table toggle; chart color/axis/options/series helpers; three Chart.js
plugins (bar values, line ends, hover crosshair). `pending` queued charts until
DOM attachment, `live` tracked instances, and rerender destroyed old charts.
Global state held tierMetric, timeMetric, minLeaf and Explore filters. The
section map controlled numbering/order. System theme changes rebuilt all charts;
beforeprint forced light and rerendered, afterprint restored the system theme.

The exporter writes rounded probabilities (four decimal places) and all combined
exports as `window.DASHBOARD_DATA` for direct disk loading. It remains unchanged.

Baseline: nine sections, 11 charts at 1440×1000. Section heights in pixels were
999, 1377, 1241, 1199, 999, 1697, 1039, 1369, 1167. Landscape Letter PDF: 18
pages. Several sections already spanned pages, so section breaks did not imply
single-page fitting.

Representative captures:

- [Baseline screen](review/baseline-screen.png)
- [Baseline print, first page](review/baseline-print.png)
- [Final screen with toolbar and dark theme](review/final-screen.png)
- [Final printed Explore slice](review/final-print-explore.png)

Full baseline/extraction DOM snapshots, full-page screen captures, PDFs and
stage-one source snapshot were captured under `/private/tmp/presentation-review/`
during implementation. The representative images above are retained in the repo.

## Stage 1 — extract existing code

Moved original styles, helpers, metric functions and renderers into ordinary
scripts behind `window.Presentation`, preserving the original map, state and print
handlers for this checkpoint. No new features were enabled yet.

**Passed:** exact browser comparison of every section's innerHTML, text, ID,
order and height against the pre-extraction snapshot. Eleven charts in both.
Extracted PDF remained 18 landscape Letter pages. All extracted scripts passed
`node --check`. Checkpoint source retained in the temporary review directory.

## Stage 2 — configuration and contract

Added registration, duplicate-ID errors, read-only exports, persistent local
state, cleanup hooks, queued chart ownership and isolated renderer failures.
Added ordering, enablement, presenter/minute labels, time totals, main/appendix
placement, theme control and print selection. Retained default original order.

**Passed:** direct-file browser tests for duplicate registration and duplicate
config IDs, configured ordering, disabled sections, a deliberately broken
renderer with cleanup and an unflushed chart queue, and another section rendering
after the failure. Repeated rerenders kept exactly 11 live charts. Chart/table
toggles, tiers/over-time metrics, selection controls, Explore carrier filtering,
system/explicit themes and print restoration passed. Offline Chart.js showed
all nine sections and their table fallbacks. Desktop/mobile had no document
horizontal overflow. Main-only and appendix-inclusive PDFs were generated.

**Passed:** extracted metrics matched the unchanged Next dashboard metric
implementation exactly for all exported model probability arrays. Hand cases
covered empty inputs, tied probabilities and one-class outcomes as well.

## Stage 3 — contributions and documentation

Added narrative, metric-card, figure, table, comparison-chart and failure-case
components, visible provenance with Unspecified fallbacks, disabled simple/custom
examples, a local SVG asset, config-controlled sequential contribution scripts,
and the optional seven-minute preset. Contributors need only their own files and
config.js. Authored material stays outside public/data/.

**Passed:** both disabled examples were absent by default and rendered when
enabled, the local image loaded, example tables rendered, the comparison added
one chart and removed it when disabled, and the custom renderer rerendered local
state. Missing provenance displayed Unspecified. The seven-minute preset retained
all nine original sections, with five in the appendix.

**Final automated checks passed:**

```sh
node --test presentation/tests/metrics.test.cjs
node presentation/tests/browser.cjs /private/tmp/presentation-review/final
```

The browser suite reported no uncaught page errors. Final test PDFs (with retained
Explore carrier YX, Brier tier metric, log-loss time metric and minimum leaf 50):
main 18 pages; with a test appendix sentinel 19 pages. Extracted PDF text confirmed
the sentinel absent from main-only and present in appendix-inclusive output.
Explore's slice note, sample count and displayed metrics survived printing.
All 18 main pages were rendered with Poppler and visually inspected as a contact
sheet; overview, tiers and filtered Explore were also inspected individually.
Chart captions stay with their charts, tables remain legible and long sections
continue without clipping. Tests also generated the seven-minute main-only PDF.

SHA-256 checks confirmed all generated input files, the exporter, dashboard
metrics and its existing test unchanged. No Next.js application, package,
lockfile, TS config or build configuration was modified.

## Known pre-existing failure and limitations

`cd UI && npm test` before and after the refactor: two tests pass, one fails.
The failure is identical:

```text
lr__t4_LEAKY log_loss:
  dashboard (rounded export) 0.313345932387803
  Python summary            0.3104346241
  existing tolerance        0.0002
```

The test and tolerance were not loosened. Fixing export precision is separate
work because this refactor preserves exported inputs and metric calculations.

Chart.js still uses the original CDN and needs network access for charts;
tables, narrative and local figures work without it. Custom scripts are trusted
repository code; render isolation does not sandbox arbitrary JavaScript or catch
all asynchronous/event-handler errors. Custom chart-only renderers must provide
a fallback. New long or unusually tall custom content needs actual print-preview
review; paper size and browser may change pagination. Speaking times are assigned
planning estimates. The original scientific claims and disclosures were retained,
not independently re-evaluated in this refactor.
