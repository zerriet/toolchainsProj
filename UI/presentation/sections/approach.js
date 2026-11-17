(function (P) {
"use strict";
const D = P.data;
const { count, monthLabel, h, html, token, slide, legend, dataTable, card, valueLabels, axis, categoryAxis, title, baseOptions, line } = P.shared;
const state = P.getSectionState("approach", {});
const rerender = (id) => P.rerender(id);
function svgNode(x, y, w, hgt, head, lines, dashed = false) {
  const text = lines.map((l, i) => `<text x="${x + 12}" y="${y + 42 + i * 16}" font-size="11.5" fill="var(--text-secondary)">${l}</text>`).join("");
  return `<rect x="${x}" y="${y}" width="${w}" height="${hgt}" rx="8" fill="var(--surface-1)" stroke="var(--axis)"${dashed ? ' stroke-dasharray="5 4"' : ""}/>
    <text x="${x + 12}" y="${y + 23}" font-size="13" font-weight="600" fill="var(--text-primary)">${head}</text>${text}`;
}
const flowArrow = (x1, x2, y) => `<line x1="${x1}" y1="${y}" x2="${x2 - 3}" y2="${y}" stroke="var(--text-secondary)" stroke-width="1.5" marker-end="url(#flow-arrow)"/>`;
function laneLabel(y, lines) {
  return lines.map((l, i) => `<text x="0" y="${y + 20 + i * 15}" font-size="${i === 0 ? 12 : 11}" ${i === 0 ? 'font-weight="600" fill="var(--text-primary)"' : 'fill="var(--muted)"'}>${l}</text>`).join("");
}

function flowchart() {
  const m = D.meta;
  const steps = D.pipeline?.steps ?? [];
  const rows = (name) => steps.find((s) => s.step === name)?.rows;
  const candidates = D.selection?.candidates ?? [];
  const selMonths = candidates[0]?.months;
  const A = [125, 350, 575, 800].map((x) => ({ x, w: 200 }));
  const B = [125, 304, 483, 662, 841].map((x) => ({ x, w: 159 }));
  const C = [125, 422, 719].map((x) => ({ x, w: 281 }));
  const svg = `
  <svg viewBox="0 0 1000 345" role="img" aria-label="Flowchart: download, validate, build features at the cutoff, one table; then monthly folds, selection on 2024, fit models, score test months, analyse; extensions: three classes, LLM, this page">
    <defs>
      <marker id="flow-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
        <path d="M0,0 L10,5 L0,10 z" fill="var(--text-secondary)"/>
      </marker>
    </defs>
    ${laneLabel(10, ["1 · Data", "pipeline", "scripts 01–02"])}
    ${svgNode(A[0].x, 10, 200, 90, "Download", [`BTS flights: ${rows("BTS monthly files") ?? "monthly"} monthly files`, `${rows("BTS nationwide rows") ? count(rows("BTS nationwide rows")) : "all"} rows nationwide`, "PIT weather (IEM), runways"])}
    ${svgNode(A[1].x, 10, 200, 90, "Validate and clean", ["schema checks on every row", "conflicting weather reports", "quarantined, never guessed"])}
    ${svgNode(A[2].x, 10, 200, 90, "Features at T − 2 h", ["4 cumulative tiers, plus a", "deliberately leaky control", "10-minute publication lag"])}
    ${svgNode(A[3].x, 10, 200, 90, "One table", [`${rows("Rows written") ? count(rows("Rows written")) : ""} PIT departures`, "time-sorted, not split", "manifest: commit + hashes"])}
    ${flowArrow(325, 350, 55)}${flowArrow(550, 575, 55)}${flowArrow(775, 800, 55)}
    <path d="M900,100 V120 H204.5 V137" fill="none" stroke="var(--text-secondary)" stroke-width="1.5" marker-end="url(#flow-arrow)"/>

    ${laneLabel(140, ["2 · Modelling", "scripts 04–07"])}
    ${svgNode(B[0].x, 140, 159, 90, "Monthly folds", ["expanding window;", "train only on labels", "known before the month"])}
    ${svgNode(B[1].x, 140, 159, 90, "Select on 2024", [`${selMonths ?? 12} months, log loss`, `${candidates.length || ""} candidate settings`, "test months untouched"])}
    ${svgNode(B[2].x, 140, 159, 90, "Fit models", ["baseline · logistic reg.", "boosted trees (+ MLP)", "× 4 tiers + leaky"])}
    ${svgNode(B[3].x, 140, 159, 90, "Score test months", [`${m.test_months[0]} → ${m.test_months[1]}`, `${m.n_months} months`, `${count(m.n_flights)} flights`])}
    ${svgNode(B[4].x, 140, 159, 90, "Analyse", ["day-level bootstrap", "permutation importance", "errors by group"])}
    ${flowArrow(284, 304, 185)}${flowArrow(463, 483, 185)}${flowArrow(642, 662, 185)}${flowArrow(821, 841, 185)}

    ${laneLabel(270, ["3 · Extensions", "scripts 05, 08–10"])}
    ${svgNode(C[0].x, 270, 281, 66, "Three-class target", ["under 15 / 15–59 / 60+ min, same tiers"], true)}
    ${svgNode(C[1].x, 270, 281, 66, "LLM in-context learning", ["local Gemma 4, 0–256 example flights"], true)}
    ${svgNode(C[2].x, 270, 281, 66, "This page", ["export; metrics recomputed in the browser"], true)}
  </svg>`;
  return h("div", { class: "box timeline" }, html(svg));
}

// Rolling-origin folds: each row trains on every earlier month and predicts one month.
function foldDiagram() {
  const settings = D.pipeline?.manifest?.settings;
  const first = settings?.start ?? "2023-01";
  const last = D.meta.test_months[1];
  const months = [];
  for (let [y, mo] = first.split("-").map(Number); `${y}-${String(mo).padStart(2, "0")}` <= last; mo === 12 ? (y++, mo = 1) : mo++) {
    months.push(`${y}-${String(mo).padStart(2, "0")}`);
  }
  const x0 = 170, x1 = 990, cell = (x1 - x0) / months.length;
  const xOf = (i) => x0 + i * cell;
  const idx = (m) => months.indexOf(m);
  const testFirst = idx(D.meta.test_months[0]);
  const selFirst = idx("2024-01"), selLast = idx("2024-12");
  const folds = [
    ["Selection fold", "2024-03"],
    ["Test fold", D.meta.test_months[0]],
    ["Test fold", last],
  ].filter(([, mo]) => idx(mo) > 0);
  const band = (a, b, label) => `<rect x="${xOf(a)}" y="18" width="${xOf(b + 1) - xOf(a)}" height="${30 + folds.length * 34}" fill="var(--wash)" stroke="var(--border)"/>
    <text x="${(xOf(a) + xOf(b + 1)) / 2}" y="12" text-anchor="middle" font-size="12" fill="var(--text-secondary)">${label}</text>`;
  const bars = folds.map(([label, mo], r) => {
    const y = 34 + r * 34, t = idx(mo);
    return `<text x="0" y="${y + 13}" font-size="12" fill="var(--text-primary)">${label}, ${monthLabel(mo)}</text>
      <rect x="${xOf(0)}" y="${y}" width="${xOf(t) - xOf(0) - 2}" height="18" rx="3" fill="var(--muted)" opacity="0.55"/>
      <rect x="${xOf(t)}" y="${y}" width="${Math.max(cell, 3)}" height="18" rx="3" fill="var(--series-1)"/>`;
  }).join("");
  const years = months.map((mo, i) => (mo.endsWith("-01") ? `<line x1="${xOf(i)}" y1="${48 + folds.length * 34}" x2="${xOf(i)}" y2="${54 + folds.length * 34}" stroke="var(--axis)"/><text x="${xOf(i) + 3}" y="${68 + folds.length * 34}" font-size="12" fill="var(--muted)">${mo.slice(0, 4)}</text>` : "")).join("");
  const height = 76 + folds.length * 34;
  const svg = `<svg viewBox="0 0 1000 ${height}" role="img" aria-label="Rolling-origin folds: each fold trains on all earlier months and predicts one month; 2024 folds choose settings, 2025-2026 folds are the test">
    ${selFirst >= 0 ? band(selFirst, selLast, "2024: choose settings") : ""}
    ${testFirst >= 0 ? band(testFirst, months.length - 1, `${monthLabel(D.meta.test_months[0])} – ${monthLabel(last)}: test, ${D.meta.n_months} folds`) : ""}
    ${bars}${years}
  </svg>`;
  return h("figure", { class: "card box" },
    h("figcaption", null, h("div", null,
      h("h3", null, "Rolling monthly folds, never a shuffled split"),
      h("p", { class: "sub" }, "Each fold trains on every earlier month whose labels were already known, then predicts one month. Three of the folds are drawn."))),
    legend([{ label: "Training months", color: "--muted" }, { label: "Month predicted", color: "--series-1" }]),
    h("div", { class: "timeline" }, html(svg)));
}

const FUNNEL = [
  ["BTS rows touching target airports, after validation", "Flights touching PIT"],
  ["Scheduled departures from target airports", "Scheduled PIT departures"],
  ["Operated departures (targets, diverted included)", "Operated departures"],
  ["  targets with an inbound leg", "…with an inbound aircraft"],
  ["  targets with a usable weather report", "…with a weather report"],
];

function renderMethod() {
  const m = D.meta;
  const steps = D.pipeline?.steps ?? [];
  const funnel = FUNNEL.flatMap(([step, label]) => {
    const found = steps.find((s) => s.step === step);
    return found ? [{ label, rows: found.rows }] : [];
  });
  const nationwide = steps.find((s) => s.step === "BTS nationwide rows")?.rows;
  const manifest = D.pipeline?.manifest;
  const settings = manifest?.settings;

  return slide("approach", "How we built it", "From public flight records to an honest forecast",
    "Two stages. The data pipeline turns public flight and weather records into one table of PIT departures, with every feature cut at two hours before departure. The modelling stage trains and scores models month by month, in time order.",
    flowchart(),
    foldDiagram(),
    funnel.length > 0 && card({
      title: "Flights at each pipeline step",
      subtitle: `From ${nationwide ? count(nationwide) : "all"} nationwide BTS records. Cancelled flights count as traffic but are not prediction targets; diverted flights are.`,
      height: funnel.length * 44 + 20,
      table: dataTable([
        { label: "Step", value: (s) => s.step.trim() },
        { label: "Rows", value: (s) => count(s.rows), numeric: true },
        { label: "Note", value: (s) => s.note },
      ], steps, true),
      config: () => ({
        type: "bar",
        data: { labels: funnel.map((f) => f.label), datasets: [{ label: "Rows", data: funnel.map((f) => f.rows), backgroundColor: token("--series-1"), borderRadius: 4, maxBarThickness: 24 }] },
        options: {
          ...baseOptions({
            x: { display: false, min: 0, max: Math.max(...funnel.map((f) => f.rows)) * 1.15 },
            y: categoryAxis({ border: { display: false } }),
            value: count,
          }),
          indexAxis: "y",
          interaction: { mode: "nearest", axis: "y", intersect: false },
          plugins: { ...baseOptions({}).plugins, valueLabels: { format: count },
            tooltip: { ...baseOptions({}).plugins.tooltip, callbacks: { label: (item) => `${count(item.parsed.x)}  Rows` } } },
        },
      }),
    }),
    h("p", { class: "slice-note" },
      settings ? `Prediction made ${settings.prediction_horizon_minutes} min before departure; data months ${settings.start} to ${settings.end}. ` : "",
      `Exported ${new Date(m.generated_utc).toLocaleString()} from code commit `, h("code", null, m.commit.slice(0, 10)),
      manifest ? `; feature table built ${new Date(manifest.created_utc).toLocaleString()}.` : "."),
  );
}

P.registerSection({ id: "approach", render: renderMethod });
})(window.Presentation);
