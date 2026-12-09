(function (P) {
"use strict";

// ---- Formatting (lib/format.ts) ----
const isNum = (v) => typeof v === "number" && !Number.isNaN(v);
const fixed = (v, d = 3) => (isNum(v) ? v.toFixed(d) : "—");
const percent = (v, d = 1) => (isNum(v) ? `${(v * 100).toFixed(d)}%` : "—");
const compact = (v) => new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(v);
const count = (v) => new Intl.NumberFormat("en").format(v);
const signed = (v, d = 3) => (isNum(v) ? `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(d)}` : "—");
function monthLabel(value) {
  const [year, month] = String(value).slice(0, 7).split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, 1)).toLocaleString("en", { month: "short", year: "2-digit", timeZone: "UTC" });
}

// ---- Models, tiers, colours (lib/models.ts) ----
const TIERS = [
  { key: "t1_schedule", label: "Schedule" },
  { key: "t2_airport_today", label: "+ PIT today" },
  { key: "t3_inbound", label: "+ Inbound aircraft" },
  { key: "t4_weather", label: "+ Weather" },
];
const LEAKY = { key: "t4_LEAKY", label: "Leaky control" };
const FAMILY = {
  hgb: { label: "Boosted trees", color: "--series-1" },
  lr: { label: "Logistic regression", color: "--series-2" },
  baseline: { label: "Hour × carrier baseline", color: "--muted" },
};
const HEADLINE = "hgb__t4_weather";
const HEADLINE_LR = "lr__t4_weather";
const LEAKY_HGB = "hgb__t4_LEAKY";
function family(model) {
  if (model === "baseline") return "baseline";
  if (model.startsWith("hgb")) return "hgb";
  if (model.startsWith("lr")) return "lr";
  return "llm";
}
function tierLabel(model) {
  const key = model.split("__")[1];
  if (key === LEAKY.key) return LEAKY.label;
  return TIERS.find((t) => t.key === key)?.label ?? "";
}
function modelLabel(model) {
  if (model === "mlp") return "MLP (3-seed ensemble)";
  const f = family(model);
  if (f === "baseline") return FAMILY.baseline.label;
  if (f === "llm") return model;
  return `${FAMILY[f].label}, ${tierLabel(model).replace(/^\+ /, "+")}`;
}
// ---- Round axis ticks: steps of 1, 2, 2.5 or 5 x 10^k (lib/scale.ts) ----
function niceAxis(values, n = 5, include = []) {
  const finite = [...values, ...include].filter((v) => typeof v === "number" && Number.isFinite(v));
  let lo = finite.length ? Math.min(...finite) : 0;
  let hi = finite.length ? Math.max(...finite) : 1;
  if (lo === hi) { lo -= 0.5; hi += 0.5; }
  const raw = (hi - lo) / Math.max(1, n - 1);
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? 10 * power;
  const start = Math.floor(lo / step + 1e-9) * step;
  const end = Math.ceil(hi / step - 1e-9) * step;
  const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9) + (step / power === 2.5 ? 1 : 0));
  return { min: start, max: end, step, format: (v) => Number(v).toFixed(decimals) };
}
const unitAxis = { min: 0, max: 1, step: 0.2, format: (v) => Number(v).toFixed(1) };

// ---- DOM helpers ----
function h(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs ?? {})) {
    if (v == null || v === false) continue;
    if (k === "style") node.style.cssText = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}
// Static markup written in this file, plus numbers formatted here (never raw data strings).
function html(markup) {
  const t = document.createElement("template");
  t.innerHTML = markup.trim();
  return t.content;
}
const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function slide(id, kicker, title, lede, ...body) {
  const number = P.orderedSections().map(entry => entry.id).indexOf(id) + 1;
  return h("section", { class: "slide", id },
    h("header", null,
      h("div", { class: "kicker" }, `${String(number).padStart(2, "0")} · ${kicker}`),
      number === 1 ? h("h1", null, title) : h("h2", { class: "title" }, title),
      lede && h("p", { class: "lede" }, lede)),
    ...body);
}
function tile(label, value, { hint, delta } = {}) {
  return h("div", { class: "box tile" },
    h("div", { class: "label" }, label),
    h("div", { class: "value" }, value),
    delta && h("div", { class: "delta", style: `color: var(${delta.good ? "--success-text" : "--critical"})` },
      `${delta.good ? "▲" : "▼"} ${delta.text}`),
    hint && h("div", { class: "hint" }, hint));
}
function notice(content, warning = false) {
  return h("div", { class: `notice${warning ? " warning" : ""}` }, warning ? "⚠ " : "", content);
}
function legend(items) {
  return h("ul", { class: "legend" }, items.map((item) =>
    h("li", null,
      item.ring ? h("span", { class: "key ring" }) : h("span", { class: "key", style: `background: var(${item.color})` }),
      item.label)));
}
function dataTable(columns, rows, scroll = false) {
  return h("div", { class: `table-wrap${scroll ? " scroll" : ""}` },
    h("table", null,
      h("thead", null, h("tr", null, columns.map((c) => h("th", { class: c.numeric ? "num" : null }, c.label)))),
      h("tbody", null, rows.map((row) =>
        h("tr", null, columns.map((c) => h("td", { class: c.numeric ? "num" : null }, c.value(row))))))));
}
function selectControl(label, value, options, onChange) {
  const select = h("select", { onchange: (e) => onChange(e.target.value) },
    options.map((o) => h("option", { value: o.value, selected: o.value === value }, o.label)));
  return h("label", null, label, select);
}

// ---- Charts (Chart.js); built after their card is in the page ----
let pending = [];
const live = [];

/** A chart card with title, legend and a table-view twin. `config` gets resolved colours. */
function card({ title, subtitle, legendItems, table, height = 300, config }) {
  const unavailable = config && typeof window.Chart !== "function";
  if (unavailable) config = null;
  const chartBox = config && h("div", { class: "chart", style: `height: ${height}px` }, h("canvas"));
  const tableBox = table && h("div", { style: config ? "display: none" : null }, table);
  const legendBox = legendItems && legendItems.length > 1 && config ? legend(legendItems) : null;
  let showingTable = !config;
  const toggle = config && table && h("button", {
    class: "toggle", type: "button",
    onclick: () => {
      showingTable = !showingTable;
      chartBox.style.display = showingTable ? "none" : "";
      tableBox.style.display = showingTable ? "" : "none";
      if (legendBox) legendBox.style.display = showingTable ? "none" : "";
      toggle.textContent = showingTable ? "Show chart" : "Show table";
    },
  }, "Show table");
  if (config) queueChart(chartBox.firstChild, config);
  return h("figure", { class: "card box" },
    h("figcaption", null, h("div", null, h("h3", null, title), subtitle && h("p", { class: "sub" }, subtitle)), toggle),
    unavailable && notice("Chart library unavailable; showing the data table."),
    legendBox, chartBox, tableBox);
}

function queueChart(canvas, config, owner = P.currentSection) {
  pending.push({ canvas, config, owner });
}
function discardCharts(id) { pending = pending.filter(item => item.owner !== id); }
function flushCharts() {
  const queued = pending;
  pending = [];
  for (const { canvas, config, owner } of queued) {
    if (!canvas.isConnected) continue;
    try { live.push(new Chart(canvas, typeof config === "function" ? config() : config)); }
    catch (error) {
      console.error(`Section ${owner} chart failed`, error);
      // Chart.js can register an instance before its constructor throws.
      window.Chart?.getChart(canvas)?.destroy();
      const figure = canvas.closest("figure");
      canvas.parentElement.style.display = "none";
      if (figure) {
        figure.querySelectorAll(".table-wrap").forEach(table => table.style.display = "");
        figure.querySelectorAll(".toggle, .legend").forEach(node => node.style.display = "none");
        figure.append(notice("Chart unavailable; showing the data table.", true));
      }
    }
  }
}
function destroyCharts(root) {
  for (let i = live.length - 1; i >= 0; i--) {
    if (!root || root.contains(live[i].canvas)) { live[i].destroy(); live.splice(i, 1); }
  }
}

// Value labels on bars (end of each bar), in a text token.
const valueLabels = {
  id: "valueLabels",
  afterDatasetsDraw(chart, _args, opts) {
    if (!opts || !opts.format) return;
    const { ctx } = chart;
    const horizontal = chart.options.indexAxis === "y";
    ctx.save();
    ctx.fillStyle = token("--text-secondary");
    ctx.font = "12px system-ui, -apple-system, sans-serif";
    chart.getDatasetMeta(0).data.forEach((bar, i) => {
      const value = chart.data.datasets[0].data[i];
      if (value == null) return;
      const text = opts.format(value);
      if (horizontal) { ctx.textAlign = "left"; ctx.textBaseline = "middle"; ctx.fillText(text, bar.x + 6, bar.y); }
      else { ctx.textAlign = "center"; ctx.textBaseline = "bottom"; ctx.fillText(text, bar.x, Math.min(bar.y, bar.base) - 4); }
    });
    ctx.restore();
  },
};
// Direct labels at the right end of each line, in a text token. Two labels that would
// overlap are both dropped (the legend and tooltip carry them), never stacked.
const endLabels = {
  id: "endLabels",
  afterDatasetsDraw(chart, _args, opts) {
    if (!opts?.labels) return;
    const ends = [];
    chart.data.datasets.forEach((ds, i) => {
      const meta = chart.getDatasetMeta(i);
      for (let k = ds.data.length - 1; k >= 0; k--) {
        const v = ds.data[k];
        if (v != null && (typeof v !== "object" || v.y != null)) { ends.push({ text: opts.labels[i], x: meta.data[k].x, y: meta.data[k].y }); break; }
      }
    });
    ends.sort((a, b) => a.y - b.y);
    const clear = ends.filter((e, j) => !(j > 0 && e.y - ends[j - 1].y < 14) && !(j < ends.length - 1 && ends[j + 1].y - e.y < 14));
    const { ctx } = chart;
    ctx.save();
    ctx.fillStyle = token("--text-secondary");
    ctx.font = "12px system-ui, -apple-system, sans-serif";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    for (const e of clear) if (e.text) ctx.fillText(e.text, e.x + 8, e.y);
    ctx.restore();
  },
};
// Vertical hairline at the hovered x on index-mode charts.
const crosshair = {
  id: "crosshair",
  afterDatasetsDraw(chart) {
    if (chart.options.interaction?.mode !== "index" || chart.config.type !== "line") return;
    const active = chart.tooltip?.getActiveElements?.() ?? [];
    if (!active.length) return;
    const { ctx, chartArea } = chart;
    const x = active[0].element.x;
    ctx.save();
    ctx.strokeStyle = token("--axis");
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x, chartArea.top); ctx.lineTo(x, chartArea.bottom); ctx.stroke();
    ctx.restore();
  },
};
if (typeof window.Chart === "function") Chart.register(valueLabels, endLabels, crosshair);

function axis(a, extra = {}) {
  return {
    min: a.min, max: a.max,
    grid: { color: token("--grid"), drawTicks: false },
    border: { color: token("--axis") },
    ticks: { color: token("--muted"), font: { size: 12 }, stepSize: a.step, callback: (v) => a.format(v), padding: 6 },
    ...extra,
  };
}
function categoryAxis(extra = {}) {
  return {
    grid: { display: false },
    border: { color: token("--axis") },
    ticks: { color: token("--muted"), font: { size: 12 }, maxRotation: 0, autoSkip: true },
    ...extra,
  };
}
function title(text) {
  return { display: true, text, color: token("--text-secondary"), font: { size: 12 } };
}
function baseOptions({ x, y, label = (v) => v, value = (v) => fixed(v), ends, extra = {} }) {
  return {
    layout: ends ? { padding: { right: 8 + Math.max(...ends.map((t) => t.length)) * 6.6 } } : undefined,
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: "index", intersect: false },
    scales: { x, y },
    plugins: {
      endLabels: ends ? { labels: ends } : {},
      legend: { display: false },
      tooltip: {
        backgroundColor: token("--surface-1"), borderColor: token("--border"), borderWidth: 1,
        titleColor: token("--text-secondary"), bodyColor: token("--text-primary"),
        titleFont: { weight: "normal", size: 12 }, bodyFont: { size: 12 }, padding: 8, boxWidth: 12, boxHeight: 2,
        callbacks: {
          title: (items) => (items.length ? label(items[0].label) : ""),
          label: (item) => `${value(item.parsed.y)}  ${item.dataset.label}`,
        },
      },
    },
    ...extra,
  };
}
function line(label, data, color, { points = true, width = 2 } = {}) {
  const c = token(color);
  return {
    label, data, borderColor: c, backgroundColor: c, borderWidth: width, tension: 0, spanGaps: true,
    pointRadius: points ? 4 : 0, pointHoverRadius: points ? 5 : 3,
    pointBorderColor: token("--surface-1"), pointBorderWidth: 2,
  };
}
// A horizontal reference line drawn as a flat series without points.
const reference = (label, value, n, color, width = 1.5) => line(label, Array(n).fill(value), color, { points: false, width });
const TIME_SERIES = [
  { key: HEADLINE, name: `${FAMILY.hgb.label}, all tiers`, color: FAMILY.hgb.color },
  { key: HEADLINE_LR, name: `${FAMILY.lr.label}, all tiers`, color: FAMILY.lr.color },
  { key: "baseline", name: FAMILY.baseline.label, color: FAMILY.baseline.color },
];

P.shared = { queueChart, discardCharts, isNum, fixed, percent, compact, count, signed, monthLabel, TIERS, LEAKY, FAMILY, HEADLINE, HEADLINE_LR, LEAKY_HGB, family, tierLabel, modelLabel, niceAxis, unitAxis, h, html, token, slide, tile, notice, legend, dataTable, selectControl, card, flushCharts, destroyCharts, valueLabels, endLabels, crosshair, axis, categoryAxis, title, baseOptions, line, reference, TIME_SERIES };
})(window.Presentation);

(function (P) {
"use strict";
const { h, slide, tile, notice, card, dataTable, token, fixed, niceAxis, categoryAxis, axis, baseOptions } = P.shared;
const specified = value => value == null || value === "" ? "Unspecified" : String(value);
function evidence(meta = {}) {
  return h("p", { class: "evidence slice-note" },
    `Source: ${specified(meta.source)} · Evaluation period: ${specified(meta.period)} · Sample size: ${specified(meta.n)} · Metric definitions: ${specified(meta.metrics)}`);
}
function narrative({ text, paragraphs = [], metadata }) {
  return h("div", { class: "narrative" },
    [text, ...paragraphs].filter(Boolean).map(p => h("p", null, p)), metadata && evidence(metadata));
}
function metricCards({ items, metadata }) {
  return h("div", null, h("div", { class: "grid cols-3" },
    items.map(item => tile(item.label, specified(item.value), { hint: item.hint }))), evidence(metadata));
}
function figure({ src, alt, caption, metadata }) {
  return h("figure", { class: "card box" },
    h("img", { src, alt: specified(alt), style: "max-width:100%; height:auto; object-fit:contain" }),
    h("figcaption", null, h("div", null, h("h3", null, specified(caption)), evidence(metadata))));
}
function table({ title, columns, rows, metadata }) {
  return card({ title, subtitle: evidence(metadata), table: dataTable(columns.map(c => ({
    label: c.label, numeric: c.numeric, value: row => specified(row[c.key]),
  })), rows) });
}
function comparisonChart({ title, rows, metric, metadata }) {
  return card({ title, subtitle: evidence(metadata),
    table: dataTable([
      { label: "Comparison", value: r => r.label },
      { label: specified(metric), numeric: true, value: r => fixed(r.value) },
    ], rows),
    config: () => ({ type: "bar", data: { labels: rows.map(r => r.label), datasets: [{
      label: specified(metric), data: rows.map(r => r.value), backgroundColor: token("--series-1"),
    }] }, options: baseOptions({ x: categoryAxis(), y: axis(niceAxis(rows.map(r => r.value), 5, [0])) }) }),
  });
}
function failureCase({ title, observed, expected, explanation, metadata }) {
  return h("article", { class: "box failure-case" }, h("h3", null, title),
    h("p", null, `Observed: ${specified(observed)}`),
    h("p", null, `Expected: ${specified(expected)}`),
    h("p", null, specified(explanation)), evidence(metadata));
}
const components = { narrative, metricCards, figure, table, comparisonChart, failureCase, evidence };
function contentSection(definition, context) {
  const blocks = definition.content.map(block => {
    if (block.type === "custom") return block.render(context);
    const render = components[block.type];
    if (!render) throw new Error(`Unknown contribution component: ${block.type}`);
    return render(block);
  });
  return slide(context.id, definition.kicker || "Team contribution", definition.title,
    definition.lede, evidence(definition.metadata), ...blocks);
}
P.components = Object.freeze({ ...components, contentSection });
P.registerContentSection = definition => P.registerSection({
  id: definition.id, render: context => contentSection(definition, context),
});
})(window.Presentation);
