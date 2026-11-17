# Team presentation contributor guide

For a step-by-step introduction with copyable templates, start with
[UI/instructions.md](../instructions.md). This document is the detailed reference.

Open `../index.html` directly in a browser. This is one scrolling presentation,
independent of the Next.js application. No server, build, local fetch, module
imports, hosting or upload step is involved. The scripts are **trusted repository
code**, with full page access; the section boundary is for ownership and failure
isolation, not a security sandbox.

## Ownership and load order

`index.html` loads the generated `public/data/data.js`, then config, metrics,
shared components, runtime, the nine built-in section scripts, and finally calls
`Presentation.start()`. Start loads the ordinary contribution scripts in the
explicit order listed in `config.contributions`, then renders. Local `<script
src>` and stylesheet elements work from `file://`; contribution files are never
fetched as data. Chart.js 4.4.1 uses the existing CDN URL; when unavailable, chart
cards show their tables and the rest of the presentation remains usable.

- `config.js`: section order, enablement, presenter, minutes, main/appendix,
  contribution script and stylesheet paths, and the seven-minute preset.
- `runtime.js`: registration, immutable exports, local state, rerenders, errors,
  chart cleanup, theme/print lifecycle.
- `shared/components.js`, `shared/styles.css`, `shared/metrics.js`: common UI,
  chart infrastructure, tokens, and the unchanged metric formulas.
- `sections/`: the original scientific narrative and result renderers.
- `contributions/`: teammate-authored content and small local datasets.
- `assets/`: local figures. Asset URLs resolve relative to `UI/index.html`.
- `public/data/`: generated pipeline exports only. Never put authored material here.

## Copy a section template

1. Copy `contributions/example.js` to `contributions/alex.js`. Keep **one** of its
   two registration examples, rename its unique ID to `alex-results`, and replace
   the illustrative material. The original examples are disabled by default.
2. Add `{ script: "presentation/contributions/alex.js",
   style: "presentation/contributions/alex.css" }` to `config.contributions`.
   Omit `style` if shared styles suffice. Dependency scripts, if any, go earlier
   in this same ordered list; do not use local fetch or module imports.
3. Add `{ id: "alex-results", presenter: "Alex", minutes: 2, enabled: true,
   placement: "main" }` at the desired position in `config.sections`.
4. Reload the file. You only need your contribution files and `config.js`;
   no runtime, exporter, entry-point or other teammate's section edits are needed.
   To replace a built-in section, disable its config row and place your own ID
   there. Duplicate registered or configured IDs produce an explicit error.

Entries within each placement retain config order. All enabled main sections
appear first; enabled appendix sections follow on the same scrolling page.
Disabled sections are absent. Numbering follows enabled display order. The top
bar shows separate speaking-time totals; these are planning estimates, not
measurements of how long a presenter will take.

## Shared components and provenance

`Presentation.registerContentSection({ id, title, kicker, lede, metadata,
content: [...] })` builds a section using content blocks:

| `type` | Fields |
| --- | --- |
| `narrative` | `text` and/or `paragraphs`, optional `metadata` |
| `metricCards` | `items: [{ label, value, hint }]`, `metadata` |
| `figure` | `src`, meaningful `alt`, `caption`, `metadata` |
| `table` | `title`, `columns: [{ key, label, numeric }]`, `rows`, `metadata` |
| `comparisonChart` | `title`, `metric`, `rows: [{ label, value }]`, `metadata` |
| `failureCase` | `title`, `observed`, `expected`, `explanation`, `metadata` |
| `custom` | `render(context)` returning a DOM element |

All data components show source, evaluation period, sample size and metric
definitions via `metadata: { source, period, n, metrics }`. Missing values show
**Unspecified**. State when a field does not apply and why; do not invent it.
Section metadata does not silently fill individual figure/table metadata: specify
it explicitly (the template reuses one object). Example values are illustrative,
not experimental findings. These checks help disclosure; they cannot validate
scientific claims. Source labels and captions remain visible in print.

Put images in `presentation/assets/` and use a path such as
`presentation/assets/my-result.png`. Small local data can be constants in your
own IIFE. For larger authored data, add an ordinary script to the contribution
list before the renderer and expose it beneath `Presentation`; include provenance.
Keep generated results separate and do not alter exported data in a renderer.

## Custom renderer contract

```js
(function (P) {
  P.registerSection({
    id: "alex-results",
    render(context) {
      const { h, slide } = context.shared;
      context.state.note ??= "My section-local value";
      return slide(context.id, "Alex's results", "A sourced title", null,
        context.components.narrative({ text: context.state.note }),
        context.components.evidence({ source: "My experiment", period: "Unspecified",
          n: "Unspecified", metrics: "Unspecified" }));
    }
  });
})(window.Presentation);
```

A renderer must synchronously return a `<section>` element. Context provides:

- `data`: deeply frozen dashboard exports, including nested arrays.
- `shared`, `metrics`, `components`: DOM/formatting helpers, original metric
  functions, and the components above. `shared.card` includes chart/table toggles.
- `state`: mutable state owned by this ID; retained across rerenders, theme and print.
- `rerender()`: rebuild just this section after updating its state.
- `charts.register(canvas, configOrFactory)`: queue a chart until its returned DOM
  is attached. Use a factory so colors resolve from current theme tokens.
- `charts.cleanup()`: destroy live charts in this section. The runtime also cleans
  them automatically before rerendering and discards failed render queues.
- `onCleanup(dispose)`: release custom listeners/resources before replacement or
  removal. Prefer element listeners via `shared.h` and shared chart cards.

Use `context.shared.card` for chart fallbacks with tables. A custom canvas-only
renderer must supply its own no-library alternative. Avoid creating Chart
instances yourself; charts must participate in automatic cleanup. Synchronous
render failures show a local error card and allow other sections to render.
Chart creation failures also fall back locally. Errors in arbitrary event
handlers or asynchronous work are the contributor's responsibility.

Wrap scripts in an IIFE so only `window.Presentation` is extended. Scope every
custom CSS selector under its section ID, e.g. `#alex-results .comparison`.
Use shared color tokens, text helpers and grid classes. Do not redefine global
`h2`, `table`, `:root`, etc. See `contributions/example.css` for a custom layout.

## Seven-minute option

The current team lineup estimates 13 minutes main and 2 minutes appendix.
Xinran’s four results sections replace the enabled overview, tiers and LLM
sections; those originals remain registered and can be re-enabled. To use the
shorter **main** presentation, enable the last line in `config.js`:

```js
Presentation.config.sections = Presentation.presets.sevenMinutes;
```

This gives problem 2 min → approach 2 min → Xinran’s four results sections 3 min.
Considerations, selection, Explore and Over time remain enabled in the appendix;
overview, tiers and the original LLM section remain disabled. Assign names and
adjust estimates in the chosen array as needed. Current export results and the
MLP and LLM results must use the same verified flight cohort. The synchronized
workflow in the root README replaces historical constants with generated scores.
Incomplete LLM inference displays a pending notice. See
[the results review follow-up](RESULTS_REVIEW.md).

## Refresh results, preview and print

From the repository root, run the existing pipeline as needed:

```sh
uv run python scripts/04_select.py --task binary
uv run python scripts/05_evaluate.py --task binary
# Optional LLM/multiclass runs: see the project and UI README.
uv run python scripts/10_export_dashboard.py
```

Reload `UI/index.html`. Check figure captions, chart/table toggles, any filters,
and light/dark themes. Select Explore filters before printing; the printed slice
note and metrics preserve those selections. Choose **Print main presentation**
or **Print main + appendix**, then Print / Save PDF (or File → Print). Printing
uses light colors and restores your prior theme afterward. Editing controls are
hidden, and section headers begin new landscape pages. Appendix stays visible
on screen even when excluded from printing.

A section can span several PDF pages. Long sections flow naturally; no CSS page
break can guarantee a one-page fit. Review actual print preview with your paper
size and browser, especially large tables and custom figures. Keep custom images
short enough for the landscape printable height. Do not hide overflow or shrink
charts until their labels become unreadable. Browser headers/footers are best
disabled in the print dialog.

## Focused verification

```sh
node --test UI/presentation/tests/metrics.test.cjs
node UI/presentation/tests/browser.cjs /tmp/presentation-verification
cd UI && npm test
```

Use Node 22+ with TypeScript stripping support (verified on Node 26). The browser
check requires `playwright` resolvable in the test environment, installed
Google Chrome and Poppler’s `pdftotext`; these are test dependencies, not required
to open the page.
It runs `runtime-browser.cjs` against a stable configuration fixture, then tests
the actual team lineup, historical cohort separation, actual bar tooltips and
printed confidence intervals. It also covers section failures, registration,
chart lifecycle, themes, filters and offline rendering, and captures screen
images and main/appendix PDFs.
No Next.js dependency or package configuration is changed for these checks.
See `VERIFICATION.md` for baseline and staged results, including the pre-existing
rounded-export metric failure; its tolerance remains unchanged.
