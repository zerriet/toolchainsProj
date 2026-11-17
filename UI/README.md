# Results dashboard

A local web dashboard for exploring the model results: what each information
tier adds, how stable the results are month by month, how the settings were
chosen, the LLM comparison, and an **Explore** page that recomputes every
metric for any slice of the test flights (month range, carrier, time of day,
inbound-aircraft status, weather, first flight of the day).

It is a static site built with Next.js. It reads only the small JSON files
written by `scripts/10_export_dashboard.py`, never the raw data or the models.

## Run it locally

You need [Node.js](https://nodejs.org) 22 or newer (developed on Node 26) and
the Python pipeline results.

**1. Produce the results** (from the repository root, if not done already):

```bash
uv run python scripts/04_select.py --task binary
uv run python scripts/05_evaluate.py --task binary
# optional: the LLM page uses scripts/08_llm_icl.py output
```

**2. Export them for the dashboard:**

```bash
uv run python scripts/10_export_dashboard.py
```

This writes `UI/public/data/*.json` (about 5 MB, mostly one entry per test
flight). Rerun it whenever the results change, then reload the browser.

**3. Start the dashboard:**

```bash
cd UI
npm install        # first time only
npm run dev
```

Open <http://localhost:3000>. Stop it with Ctrl+C.

## Single-page HTML version (no Node needed)

`UI/index.html` is a modular team presentation on one scrolling page. It is
separate from the Next.js dashboard, and opens directly from disk after the
export step. It reads the same generated `public/data/data.js`; no Node build
or server is needed to view it.

The current team lineup shows problem, approach, considerations, selection,
Xinran’s four results sections, and Explore (13 estimated minutes), followed by
Over time in the appendix (2 minutes). The original overview, tiers and LLM
sections remain registered but disabled in configuration.
`presentation/config.js` controls ordering, presenters, speaking-time estimates,
enabled sections, appendix placement, and which ordinary contribution scripts
load. It also includes an optional seven-minute main presentation with the
remaining material in the appendix.

Use the top bar to print main content or include the appendix, then Print /
Save PDF (or File → Print). Printing switches to light colors, starts sections
on landscape pages and hides controls. Long sections can span multiple pages;
Explore prints the selected slice. Charts use Chart.js from cdnjs; if unavailable,
the narrative, figures and tables still render.

See the [contributor guide](presentation/README.md) to add or replace a section
by editing your own contribution files and the presentation configuration.
Start with [instructions.md](instructions.md) for copyable component templates
and step-by-step setup.
See [staged verification](presentation/VERIFICATION.md) for baseline checks and
known limitations. The [PR #7 follow-up](presentation/RESULTS_REVIEW.md) explains
cohort separation, artifact availability and current regression checks.

## Other commands (inside `UI/`)

| Command | What it does |
|---|---|
| `npm test` | Checks the browser's metric code; on the exported data it must match `results/binary/summary.csv` for every model |
| `npm run typecheck` | TypeScript type check |
| `npm run build` | Builds the static site into `out/` (includes the exported data) |
| `npm start` | Serves `out/` locally to preview the built site |

## Pages

| Page | Shows |
|---|---|
| Overview | Headline ROC-AUC, key numbers, rows at each pipeline step, timing assumptions, provenance |
| Tiers | Each metric by tier for boosted trees and logistic regression vs the baseline; gain per tier; morning vs later flights; leaky control |
| Over time | Each metric per test month, and the monthly late share |
| Explore | Filters; live ROC curves, calibration and a metrics table for the chosen slice |
| Selection | 2024 validation curves for the tree settings, the ten best settings, logistic regression |
| LLM | LLM ROC-AUC against the number of examples, thinking budget, cost; clearly flagged when it is a `--test` run |

Pages for results that were not exported (no selection, no LLM run) say so
and show the command that produces them.

## Design notes

- **Numbers agree with Python.** Metrics follow scikit-learn's definitions and
  the project's 1e-12 probability clipping. `npm test` compares them with
  `summary.csv`. Rounding exported probabilities can change recomputed metrics.
  **Known pre-existing failure:** `lr__t4_LEAKY` log loss is 0.3133459324 from the
  rounded export versus 0.3104346241 in Python, exceeding the existing 2e-4
  tolerance. This refactor preserves the formulas, exports, test and tolerance.
- **Colours** come from a validated palette (checked for colour-blind
  separation and contrast in light and dark mode). They follow the model family
  everywhere: boosted trees blue, logistic regression orange, baseline grey,
  LLM models from aqua. Every chart has a legend and a table view.
- **Light and dark mode** follow the system; the Theme button overrides it.

## Hosting it later

`npm run build` produces a plain static site in `out/`, so any static host
works (Vercel, Netlify, GitHub Pages). For a sub-path such as GitHub Pages,
build with `NEXT_PUBLIC_BASE_PATH=/<repo-name> npm run build`.

Before publishing, decide whether to include the per-flight file
(`flights_binary.json`): it holds one row per test flight (date, carrier,
destination, outcome and predicted probabilities). The source is public BTS
data, but the team may prefer to publish only the summaries. `UI/public/data/`
is ignored by Git, so nothing is published by accident.
