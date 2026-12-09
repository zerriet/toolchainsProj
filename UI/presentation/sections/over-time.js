(function (P) {
"use strict";
const D = P.data;
const { fixed, percent, count, monthLabel, niceAxis, h, token, slide, dataTable, selectControl, card, axis, categoryAxis, title, baseOptions, line, TIME_SERIES } = P.shared;
const { brier } = P.metrics;
const state = P.getSectionState("over-time", { timeMetric: "roc_auc" });
const rerender = (id) => P.rerender(id);
const TIME_METRICS = [
  { value: "roc_auc", label: "ROC-AUC" },
  { value: "pr_auc", label: "PR-AUC" },
  { value: "brier", label: "Brier score (lower is better)" },
  { value: "log_loss", label: "Log loss (lower is better)" },
];

function renderOverTime() {
  const metric = state.timeMetric;
  const folds = D.fold_metrics_binary;
  const months = [...new Set(folds.map((r) => r.test_month))].sort();
  const rows = months.map((month) => {
    const entry = { month };
    for (const s of TIME_SERIES) entry[s.key] = folds.find((r) => r.test_month === month && r.model === s.key)?.[metric] ?? null;
    const base = folds.find((r) => r.test_month === month && r.model === "baseline");
    entry.late = base?.pos_rate ?? null;
    entry.n = base?.n ?? null;
    return entry;
  });
  const label = TIME_METRICS.find((m) => m.value === metric).label;
  const yAxis = niceAxis(rows.flatMap((r) => TIME_SERIES.map((s) => r[s.key])));
  const lateAxis = niceAxis(rows.map((r) => r.late), 5, [0]);
  const labels = months.map(monthLabel);

  return slide("over-time", "Over time", "Month by month",
    "Each test month is predicted by models trained on every earlier month whose labels were already known (rolling origin, expanding window). The spread across months is the honest error bar.",
    h("div", { class: "controls" }, selectControl("Metric", metric, TIME_METRICS, (v) => { state.timeMetric = v; rerender("over-time"); })),
    card({
      title: `${label} per test month`,
      height: 320,
      legendItems: TIME_SERIES.map((s) => ({ label: s.name, color: s.color })),
      table: dataTable([
        { label: "Month", value: (r) => monthLabel(r.month) },
        ...TIME_SERIES.map((s) => ({ label: s.name, value: (r) => fixed(r[s.key]), numeric: true })),
      ], rows),
      config: () => ({
        type: "line",
        data: { labels, datasets: TIME_SERIES.map((s) => line(s.name, rows.map((r) => r[s.key]), s.color, { points: false })) },
        options: baseOptions({ x: categoryAxis({ offset: true }), y: axis(yAxis), ends: ["Boosted trees", "Logistic regression", "Baseline"] }),
      }),
    }),
    card({
      title: "Share of test flights departing 15+ minutes late",
      subtitle: "Context for the chart above: summer storms and holiday peaks raise the late share.",
      height: 220,
      table: dataTable([
        { label: "Month", value: (r) => monthLabel(r.month) },
        { label: "Flights", value: (r) => count(r.n), numeric: true },
        { label: "Late share", value: (r) => percent(r.late), numeric: true },
      ], rows),
      config: () => ({
        type: "bar",
        data: { labels, datasets: [{ label: "Late share", data: rows.map((r) => r.late), backgroundColor: token("--series-1"), borderRadius: 4, maxBarThickness: 24 }] },
        options: baseOptions({ x: categoryAxis(), y: axis({ ...lateAxis, format: (v) => percent(v, 0) }), value: (v) => percent(v) }),
      }),
    }));
}

P.registerSection({ id: "over-time", render: renderOverTime });
})(window.Presentation);
