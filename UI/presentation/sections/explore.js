(function (P) {
"use strict";
const D = P.data;
const { fixed, percent, count, signed, monthLabel, HEADLINE, HEADLINE_LR, modelLabel, niceAxis, unitAxis, h, token, slide, tile, notice, dataTable, selectControl, card, axis, title, baseOptions, line, TIME_SERIES } = P.shared;
const { rocAuc, brier, logLoss, rocCurve, calibration, allMetrics } = P.metrics;
const state = P.getSectionState("explore", { explore: null });
const rerender = (id) => P.rerender(id);
const COMPARED = TIME_SERIES;
const HOUR_BANDS = [
  { value: "all", label: "All day" },
  { value: "early", label: "Before 09:00" },
  { value: "late_morning", label: "09:00–11:59" },
  { value: "afternoon", label: "12:00–16:59" },
  { value: "evening", label: "17:00 and later" },
];
const INBOUND = [
  { value: "all", label: "Any" },
  { value: "arrived", label: "Arrived" },
  { value: "airborne", label: "Airborne (left its origin)" },
  { value: "overdue", label: "Overdue" },
  { value: "not_due", label: "Not due yet" },
  { value: "none", label: "No inbound aircraft" },
];
const WEATHER = [{ value: "all", label: "Any" }, { value: "bad", label: "Rain, snow, storm or fog" }, { value: "clear", label: "None of those" }];
const FIRST = [{ value: "all", label: "Any" }, { value: "yes", label: "Yes" }, { value: "no", label: "No" }];
const MIN_FLIGHTS = 200;

function inBand(hour, band) {
  if (band === "early") return hour < 9;
  if (band === "late_morning") return hour >= 9 && hour < 12;
  if (band === "afternoon") return hour >= 12 && hour < 17;
  if (band === "evening") return hour >= 17;
  return true;
}

const F = D?.flights_binary ?? { date: [], carrier: [], y: [] };
const flightMonths = F.date.map((d) => d.slice(0, 7));
const monthOptions = [...new Set(flightMonths)].sort().map((m) => ({ value: m, label: monthLabel(m) }));
const carrierOptions = (() => {
  const tally = new Map();
  for (const c of F.carrier) tally.set(c, (tally.get(c) ?? 0) + 1);
  return [...tally.entries()].sort((a, b) => b[1] - a[1]).map(([c, n]) => ({ value: c, label: `${c} (${count(n)})` }));
})();
const defaultFilters = () => ({
  from: monthOptions[0]?.value, to: monthOptions[monthOptions.length - 1]?.value,
  carrier: "all", band: "all", inbound: "all", weather: "all", first: "all",
});
state.explore = defaultFilters();

function sliceFlights(f) {
  const index = [];
  for (let i = 0; i < F.y.length; i++) {
    if (flightMonths[i] < f.from || flightMonths[i] > f.to) continue;
    if (f.carrier !== "all" && F.carrier[i] !== f.carrier) continue;
    if (!inBand(F.hour[i], f.band)) continue;
    if (f.inbound !== "all" && F.inbound[i] !== f.inbound) continue;
    if (f.weather !== "all" && F.bad_weather[i] !== (f.weather === "bad" ? 1 : 0)) continue;
    if (f.first !== "all" && F.first_flight[i] !== (f.first === "yes" ? 1 : 0)) continue;
    index.push(i);
  }
  const y = index.map((i) => F.y[i]);
  const metrics = {}, probs = {};
  for (const [model, p] of Object.entries(F.p)) {
    probs[model] = index.map((i) => p[i]);
    metrics[model] = allMetrics(y, probs[model]);
  }
  return { index, y, metrics, probs };
}

function describeSlice(f) {
  const parts = [];
  const isAll = f.from === monthOptions[0].value && f.to === monthOptions[monthOptions.length - 1].value;
  parts.push(isAll ? "all test months" : `${monthLabel(f.from)} to ${monthLabel(f.to)}`);
  if (f.carrier !== "all") parts.push(`carrier ${f.carrier}`);
  if (f.band !== "all") parts.push(HOUR_BANDS.find((b) => b.value === f.band).label);
  if (f.inbound !== "all") parts.push(`inbound: ${INBOUND.find((b) => b.value === f.inbound).label}`);
  if (f.weather !== "all") parts.push(`weather: ${WEATHER.find((b) => b.value === f.weather).label}`);
  if (f.first !== "all") parts.push(f.first === "yes" ? "first flight of the day" : "not the first flight of the day");
  return `Slice shown: ${parts.join(", ")}.`;
}

function renderExplore() {
  const f = state.explore;
  const set = (key) => (v) => { state.explore = { ...state.explore, [key]: v }; rerender("explore"); };
  const slice = sliceFlights(f);
  const total = F.y.length;
  const best = slice.metrics[HEADLINE], base = slice.metrics.baseline;
  const positives = slice.y.reduce((a, b) => a + b, 0);
  const tooFew = slice.index.length < MIN_FLIGHTS || positives < 10;

  let curves = null;
  if (!tooFew) {
    const cal = COMPARED.filter((s) => s.key !== HEADLINE_LR).map((s) => ({ ...s, points: calibration(slice.y, slice.probs[s.key]) }));
    // One axis for both directions, so the diagonal really is "predicted = observed".
    const calAxis = niceAxis(cal.flatMap((s) => s.points.flatMap((p) => [p.predicted, p.observed])), 5, [0]);
    curves = { roc: COMPARED.map((s) => ({ ...s, points: rocCurve(slice.y, slice.probs[s.key]) })), cal, calAxis };
  }
  const xy = (xa, ya, xTitle, yTitle, label, value) => baseOptions({
    x: axis(xa, { type: "linear", title: title(xTitle), grid: { color: token("--grid") } }),
    y: axis(ya, { title: yTitle ? title(yTitle) : undefined }),
    label, value,
    extra: { interaction: { mode: "nearest", intersect: false } },
  });
  const diagonal = (lo, hi) => ({ label: "", data: [{ x: lo, y: lo }, { x: hi, y: hi }], borderColor: token("--axis"), borderWidth: 1, pointRadius: 0, pointHoverRadius: 0 });
  const noDiagonalTooltip = (item) => item.dataset.label !== "";

  return slide("explore", "Explore", "Explore the test flights",
    `Choose a slice of the ${count(total)} test flights. Every number and chart below is recomputed for that slice in your browser, with the same definitions as the Python evaluation.`,
    h("div", { class: "controls" },
      selectControl("From", f.from, monthOptions, set("from")),
      selectControl("To", f.to, monthOptions, set("to")),
      selectControl("Carrier", f.carrier, [{ value: "all", label: "All carriers" }, ...carrierOptions], set("carrier")),
      selectControl("Scheduled departure", f.band, HOUR_BANDS, set("band")),
      selectControl("Inbound aircraft at the cutoff", f.inbound, INBOUND, set("inbound")),
      selectControl("Weather at the cutoff", f.weather, WEATHER, set("weather")),
      selectControl("First flight of the day", f.first, FIRST, set("first")),
      h("button", { class: "reset", type: "button", onclick: () => { state.explore = defaultFilters(); rerender("explore"); } }, "Reset")),
    h("div", { class: "slice-note" }, describeSlice(f)),
    h("div", { class: "grid cols-4" },
      tile("Flights in this slice", count(slice.index.length), { hint: `${percent(slice.index.length / total)} of all test flights` }),
      tile("Departed 15+ min late", percent(best?.posRate), { hint: `${count(positives)} flights` }),
      tile("ROC-AUC, boosted trees (all tiers)", fixed(best?.rocAuc), {
        delta: best?.rocAuc != null && base?.rocAuc != null ? { text: `${signed(best.rocAuc - base.rocAuc)} vs baseline`, good: best.rocAuc >= base.rocAuc } : null,
      }),
      tile("PR-AUC, boosted trees", fixed(best?.prAuc), { hint: `chance level = late share (${percent(best?.posRate)})` })),
    tooFew && notice(`This slice has ${count(slice.index.length)} flights (${count(positives)} late). Metrics on fewer than ${MIN_FLIGHTS} flights or 10 late flights are too noisy to read, so the curves are hidden.`, true),
    curves && h("div", { class: "grid cols-2" },
      card({
        title: "ROC curves for this slice",
        subtitle: "Higher and further left is better; the diagonal is guessing.",
        height: 320,
        legendItems: curves.roc.map((s) => ({ label: `${s.name} (${fixed(slice.metrics[s.key]?.rocAuc)})`, color: s.color })),
        table: dataTable([
          { label: "Model", value: (s) => s.name },
          { label: "ROC-AUC", value: (s) => fixed(slice.metrics[s.key]?.rocAuc), numeric: true },
          { label: "Points", value: (s) => String(s.points.length), numeric: true },
        ], curves.roc),
        config: () => {
          const options = xy(unitAxis, unitAxis, "False-alarm rate", "Late flights caught",
            (v) => `False-alarm rate ${Number(v).toFixed(2)}`, (v) => `${(v * 100).toFixed(0)}% caught`);
          options.plugins.tooltip.filter = noDiagonalTooltip;
          options.plugins.tooltip.callbacks.title = (items) => (items.length ? `False-alarm rate ${items[0].parsed.x.toFixed(2)}` : "");
          return {
            type: "line",
            data: { datasets: [diagonal(0, 1), ...curves.roc.map((s) => line(s.name, s.points, s.color, { points: false }))] },
            options,
          };
        },
      }),
      card({
        title: "Calibration for this slice",
        subtitle: "Each dot is a tenth of the flights, ranked by predicted risk. On the diagonal, predictions match how often flights were late.",
        height: 320,
        legendItems: curves.cal.map((s) => ({ label: s.name, color: s.color })),
        table: dataTable([
          { label: "Model", value: (r) => r.name },
          { label: "Mean predicted", value: (r) => percent(r.predicted), numeric: true },
          { label: "Observed late", value: (r) => percent(r.observed), numeric: true },
          { label: "Flights", value: (r) => count(r.n), numeric: true },
        ], curves.cal.flatMap((s) => s.points.map((p) => ({ name: s.name, ...p })))),
        config: () => {
          const a = { ...curves.calAxis, format: (v) => percent(v, 0) };
          const options = xy(a, a, "Predicted chance of 15+ min late", null, (v) => v, (v) => `${percent(v)} late`);
          options.plugins.tooltip.filter = noDiagonalTooltip;
          options.plugins.tooltip.callbacks.title = (items) => (items.length ? `Predicted ${percent(items[0].parsed.x)}` : "");
          return {
            type: "line",
            data: { datasets: [diagonal(a.min, a.max), ...curves.cal.map((s) => line(s.name, s.points.map((p) => ({ x: p.predicted, y: p.observed })), s.color))] },
            options,
          };
        },
      })),
    card({
      title: "Every model on this slice",
      subtitle: "Leaky control rows use information from after the cutoff; they are a comparison, not a usable model.",
      table: dataTable([
        { label: "Model", value: (m) => modelLabel(m) },
        { label: "ROC-AUC", value: (m) => fixed(slice.metrics[m].rocAuc), numeric: true },
        { label: "PR-AUC", value: (m) => fixed(slice.metrics[m].prAuc), numeric: true },
        { label: "Brier", value: (m) => fixed(slice.metrics[m].brier), numeric: true },
        { label: "Log loss", value: (m) => fixed(slice.metrics[m].logLoss), numeric: true },
      ], Object.keys(slice.metrics)),
    }));
}

P.registerSection({ id: "explore", render: renderExplore });
})(window.Presentation);
