# Adding your presentation components

Use this guide to add your part to the scrolling presentation in `UI/index.html`.
You only need your own contribution files and `UI/presentation/config.js`.
The Next.js dashboard is a separate application.

## 1. Create your contribution file

Create `UI/presentation/contributions/alex.js`, replacing `alex` with your name
or topic. Start with this working content definition:

```js
(function (P) {
  "use strict";

  const metadata = {
    source: "Unspecified",
    period: "Unspecified",
    n: "Unspecified",
    metrics: "Unspecified",
  };

  P.registerContentSection({
    id: "alex-results",
    title: "Your section title",
    kicker: "Team contribution",
    lede: "One sentence explaining what this section shows.",
    metadata,
    content: [
      {
        type: "narrative",
        paragraphs: [
          "Explain the question you investigated.",
          "Describe the result and its limitations.",
        ],
      },
      {
        type: "table",
        title: "Your comparison",
        metadata,
        columns: [
          { key: "name", label: "Method" },
          { key: "result", label: "Result" },
        ],
        rows: [
          { name: "Your method", result: "Unspecified" },
        ],
      },
    ],
  });
})(window.Presentation);
```

Choose a unique ID using lowercase letters, digits and hyphens, starting with a
letter. Replace the placeholder text and source information with your own work.
Do not invent missing evaluation dates, sample sizes or metric definitions;
missing metadata is visibly labeled **Unspecified**.

For a larger example, copy `presentation/contributions/example.js`. It contains
two separate section registrations: keep the one you need, or rename both IDs
and configure them separately. Its numbers and diagram are explicitly illustrative.

## 2. Load and position your section

Edit `UI/presentation/config.js` in two places.

Add your ordinary script to `Presentation.config.contributions`:

```js
{ script: "presentation/contributions/alex.js" },
```

Add your section at the desired position in `Presentation.config.sections`:

```js
{
  id: "alex-results",
  presenter: "Alex",
  minutes: 2,
  enabled: true,
  placement: "main",
},
```

The ID must match your registration. Use `enabled: false` to hide it or
`placement: "appendix"` to put it after the main presentation. Order follows the
configuration within each placement. The toolbar totals the configured minutes.
To replace an existing section, disable its row and insert your own row there.
Do not register a second renderer with the same ID.

If the seven-minute preset is active, edit its section array instead: the final
assignment in `config.js` replaces `config.sections` with that preset. Your script
still belongs in `config.contributions`.

You do not need to edit `index.html`, the runtime, the exporter, or a teammate's
section. Contribution scripts load sequentially in their configured order.

## 3. Add figures, data and other components

These content block types are available:

| Type | What to supply |
| --- | --- |
| `narrative` | `text` or `paragraphs` |
| `metricCards` | `items: [{ label, value, hint }]` and `metadata` |
| `figure` | `src`, `alt`, `caption` and `metadata` |
| `table` | `title`, `columns`, `rows` and `metadata` |
| `comparisonChart` | `title`, `metric`, `rows: [{ label, value }]` and `metadata` |
| `failureCase` | `title`, `observed`, `expected`, `explanation` and `metadata` |
| `custom` | `render(context)` returning a DOM element |

Supply provenance for each data component. Reuse the `metadata` object when it
applies to the whole experiment; section metadata does not automatically fill
individual figures or tables.

Put your figures in `UI/presentation/assets/`. Add an image block like this:

```js
{
  type: "figure",
  src: "presentation/assets/alex-result.png",
  alt: "Describe the figure for someone who cannot see it",
  caption: "Describe the result shown in this figure",
  metadata,
},
```

Paths resolve relative to `UI/index.html`, including image paths. Keep small
authored datasets as constants in your contribution file. Larger authored data
can use an ordinary script listed before your renderer in `config.contributions`;
expose it under `Presentation` and document its source. Do not use module imports
or fetch local files: the presentation must open directly from disk.

`UI/public/data/` contains generated exports only. Never store your own writing,
figures or datasets there. Read existing experimental exports through
`context.data` in a custom renderer; they are deeply frozen.

## 4. Use a custom layout or interaction

Use `P.registerSection` instead of `P.registerContentSection` when you need full
control. This is a separate template; do not register both with the same ID:

```js
(function (P) {
  "use strict";
  P.registerSection({
    id: "alex-results",
    render(context) {
      const { h, slide } = context.shared;
      context.state.showDetails ??= false;

      return slide(context.id, "Team contribution", "Your section title", null,
        context.components.narrative({ text: "Explain your result here." }),
        context.components.evidence({
          source: "Unspecified", period: "Unspecified",
          n: "Unspecified", metrics: "Unspecified",
        }),
        h("button", {
          type: "button",
          class: "reset editing-controls",
          onclick: () => {
            context.state.showDetails = !context.state.showDetails;
            context.rerender();
          },
        }, "Toggle details"),
        context.state.showDetails && h("p", null, "Your supporting details."));
    },
  });
})(window.Presentation);
```

Return a section element synchronously. `context.shared` provides DOM,
formatting and chart helpers; `context.components` provides the components above;
`context.metrics` provides the existing metric calculations. `context.state` is
local to your section and survives theme changes and printing.

Use `context.shared.card` for charts with a table fallback, or register custom
charts with `context.charts.register(canvas, configOrFactory)`. The runtime creates
queued charts after DOM attachment and cleans them up before replacement. Use
`context.onCleanup(dispose)` for custom listeners or resources. Custom canvas-only
layouts must provide their own fallback when Chart.js is unavailable.

For custom CSS, create `presentation/contributions/alex.css` and add its path to
your script's configuration entry:

```js
{
  script: "presentation/contributions/alex.js",
  style: "presentation/contributions/alex.css",
},
```

Scope every selector to your section ID, for example:

```css
#alex-results .comparison { display: grid; gap: 1rem; }
```

Use shared theme tokens such as `var(--text-primary)` and `var(--surface-1)`.
Avoid global CSS selectors and additional globals. Section scripts are trusted
repository code; error isolation is not a JavaScript security sandbox.

## 5. Preview, print and share

Open `UI/index.html` directly in your browser and reload after editing. No server
or build is required. If generated results are missing or have changed, run this
from the repository root after the model evaluation has completed:

```sh
uv run python scripts/10_export_dashboard.py
```

Check your section, image loading, chart/table views, custom interactions, and
light/dark themes. Chart.js uses a CDN; without network access, shared chart cards
show tables while text and local figures remain available.

Select any Explore filters before printing. Choose **Print main presentation**
or **Print main + appendix** in the toolbar, then **Print / Save PDF**. Printing
uses light colors, hides controls and preserves the selected Explore slice.
Review the actual PDF: long sections may span pages, and large custom figures
need to fit the printable landscape height. Captions and source labels should
remain readable. Disable browser headers and footers in the print dialog.

Commit your contribution script, any authored assets/styles, and the config
change. Generated data, dependencies and Next.js build outputs are ignored.

For the complete API and verification commands, see
[the contributor reference](presentation/README.md). The pre-existing exported
probability rounding failure is recorded in
[the verification notes](presentation/VERIFICATION.md); do not loosen its tolerance.
