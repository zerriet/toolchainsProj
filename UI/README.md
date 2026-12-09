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
| `npm test` | Checks the browser's metric code; on the exported data it must match `results/binary/summary.csv` for every model, and the public Explore slices must match it too |
| `npm run typecheck` | TypeScript type check |
| `npm run build` | Builds the static site into `out/` (includes the exported data) |
| `npm run build:public` | Builds the public site: aggregates only, from `UI/public-export/` (see below) |
| `npm start` | Serves `out/` locally to preview the built site |

## Pages

| Page | Shows |
|---|---|
| Overview | Headline ROC-AUC, key numbers, rows at each pipeline step, timing assumptions, provenance |
| Tiers | Each metric by tier for boosted trees and logistic regression vs the baseline; gain per tier; morning vs later flights; leaky control |
| Over time | Each metric per test month, and the monthly late share |
| Explore | Filters; live ROC curves, calibration and a metrics table for the chosen slice. Public site: one filter at a time, pre-computed |
| Selection | 2024 validation curves for the tree settings, the ten best settings, logistic regression |
| LLM | Full-cohort run: Gemma vs every model on the same flights, with 95% day-resampled intervals, the 60+ min comparison and cost; "pending" until every flight has a reply. Older sampled or `--test` runs: ROC-AUC against the number of examples |

Pages for results that were not exported (no selection, no LLM run) say so
and show the command that produces them.

## Design notes

- **Numbers agree with Python.** Metrics follow scikit-learn's definitions and
  the project's 1e-12 probability clipping. `npm test` compares them with
  `summary.csv`. Rounding exported probabilities can change recomputed metrics.
  Older four-decimal exports have a known `lr__t4_LEAKY` log-loss failure
  (0.3133459324 versus Python 0.3104346241). The synchronized exporter now
  preserves probability precision; test formulas and tolerances remain unchanged.
- **Colours** come from a validated palette (checked for colour-blind
  separation and contrast in light and dark mode). They follow the model family
  everywhere: boosted trees blue, logistic regression orange, baseline grey,
  LLM models from aqua. Every chart has a legend and a table view.
- **Light and dark mode** follow the system; the Theme button overrides it.

## Public site (phones)

Live at **https://ashy-smoke-0a5d3e200.3.azurestaticapps.net** (Azure Static Web
Apps, free tier: app `pit-delays`, resource group `rg-toolchain`). The QR code
is `presentation/assets/dashboard-qr.png`, shown on the deck's closing slide.

It publishes **aggregates only**. There is no per-flight file, no `data.js` and no flight
IDs; the local site and the deck keep the full data.

```sh
# from the repository root
uv run python scripts/10_export_dashboard.py --unified --allow-pending-llm --public --out UI/public-export
cd UI
npm run build:public          # next build in public mode, then swaps in UI/public-export
./scripts/deploy-azure.sh     # needs `az login`; fetches the deploy key at run time
```

- `--public` writes the summary files plus `explore_slices.json`: Explore's
  numbers for every one-filter slice (month, carrier, time of day, inbound
  status, weather, first flight), computed in Python with the same definitions
  as `lib/metrics.ts` (`lib/slices.test.ts` checks this). Slices under 200
  flights or 10 late flights are not published; leaky-control rows are left out of
  Explore. It refuses to write into `public/data/`, which feeds the deck.
- `build:public` fails if `out/` contains per-flight data, flight IDs, local
  paths, or exceeds 8 MB. `deploy-azure.sh` refuses anything that is not a
  public build.
- `public/staticwebapp.config.json` caches `/data/*` for 5 minutes, so a
  redeploy reaches phones quickly. Drop `--allow-pending-llm` once both LLM tasks
  are complete.
- Other static hosts work too: upload `out/` after `npm run build:public`.

## Synchronize every model on the same test flights

The root README documents `scripts/11_sync_results.py`: complete 20-month data,
2024-only selection, binary/multiclass evaluation, the three-seed MLP and Gemma
26B on every test flight. `scripts/10_export_dashboard.py --unified` checks exact
flight IDs and observed outcomes before publishing. It includes MLP results in
the browser's metrics and never substitutes sampled LLM or historical scores.
The interim export marks LLM inference pending; only complete full-cohort results
are displayed. Current tracked metrics and cohort/code fingerprints are generated
in `docs/modeling/CURRENT_RESULTS.json`; raw predictions stay ignored.
