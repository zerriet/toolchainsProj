# PIT Departure Delays — Astro presentation

A static Astro recreation of the active `/presentation` page. Each of its 12 sections is authored directly in an `.astro` component. The section order is explicit in `src/pages/index.astro`; there is no browser-side content registry or contribution loader.

## Run locally

Requires Node 22.12 or newer.

```sh
cd presentation
npm ci
npm run dev
```

Open the local URL printed by Astro. For a production build:

```sh
npm run build
npm run preview
```

The `dist/` folder is a standalone static website. Serve it over HTTP; opening `index.html` with `file://` does not support module scripts or the calculation worker.

## Editing

- `src/components/sections/`: direct HTML for each active section, including narrative, SVG diagrams, tables, controls, and initial metric values.
- `src/styles/presentation.css`: the original light palette, spacing, responsive layouts, and print rules.
- `src/chart-data/`: the matching initial chart datasets/options and the four month-by-month metric views.
- `src/scripts/`: chart initialization, control listeners, and calculation functions. JavaScript updates the existing Explore and Over time elements; it does not render section content.
- `src/chart-data/flights.json`: the exported test-flight columns needed by the filters. It loads only after the first filter change, inside a Web Worker. Astro emits it as a separate asset via a `?url` import, keeping the records out of the JavaScript bundles. The worker retains the data for subsequent changes.

The initial HTML and chart data preserve the current exported results as a snapshot. When presenting a new experiment, update the numbers in the HTML and corresponding chart datasets together; replace `src/chart-data/flights.json` with the new export's `flights_binary` object (only `date`, `hour`, `carrier`, `inbound`, `first_flight`, `bad_weather`, `y`, and `p` are required). Update the filter options and initial Explore results to match.

## What was removed

The new site excludes disabled slides, example contributions and assets, presentation presets, generic DOM/content builders, runtime registration, sequential script loading, full-page rerenders, deep freezing of the flight arrays, and the Chart.js CDN dependency.

Charts initialize near the viewport. The initial narrative, tables and metrics are static HTML; with JavaScript disabled, the chart tables remain visible. Filtering uses the same evaluation formulas as the original and runs off the main browser thread.

## Verify parity

With Google Chrome installed:

```sh
npm run build
npm test
```

The browser check serves the original and production build locally, using the same local Chart.js version for both. It checks all 12 sections, content, section dimensions, all eight chart canvases, chart/table toggles, Explore filters/reset, every Over time metric, widths of 390/760/1440 pixels, print layout, no-JavaScript tables, and browser errors. Screenshots, a PDF and a JSON report are written to `/tmp/presentation-astro-verification` (override with `ARTIFACT_DIR`).

## Data and fallback (R28)

- `src/chart-data/flights.json` holds one row per test flight, so it is
  gitignored. Rebuild it from the local export with `npm run sync-data`
  (after `scripts/10_export_dashboard.py`).
- Slide numbers and `charts.json`/`time.json` are a snapshot of the R26
  20-month export (70,055 flights). The LLM slide uses the full-cohort Gemma run;
  its 60+ min bullet is from the exploratory sample until that run completes.
- Fallback deck: `UI/presentation/` (open `UI/index.html`), data-driven and tested.
