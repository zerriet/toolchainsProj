(function (P) {
"use strict";
const D = P.data;
const { fixed, signed, TIERS, LEAKY, FAMILY, modelLabel, niceAxis, h, token, slide, tile, dataTable, selectControl, card, valueLabels, axis, categoryAxis, title, baseOptions, line, reference } = P.shared;
const { brier } = P.metrics;
const state = P.getSectionState("tiers", { tierMetric: "roc_auc" });
const rerender = (id) => P.rerender(id);
const TIER_METRICS = [
  { value: "roc_auc", label: "ROC-AUC (ranking)" },
  { value: "pr_auc", label: "PR-AUC (finding late flights)" },
  { value: "brier", label: "Brier score (lower is better)" },
  { value: "log_loss", label: "Log loss (lower is better)" },
];

function renderTiers() {
  const metric = state.tierMetric;
  const rows = D.summary_binary;
  const get = (model) => rows.find((r) => r.model === model);
  const baseline = get("baseline");
  const tierRows = TIERS.map((t) => ({ tier: t.label, hgb: get(`hgb__${t.key}`)?.[metric] ?? null, lr: get(`lr__${t.key}`)?.[metric] ?? null }));
  const gains = TIERS.map((t, i) => {
    const current = get(`hgb__${t.key}`)?.roc_auc ?? 0;
    const previous = i === 0 ? baseline?.roc_auc ?? 0 : get(`hgb__${TIERS[i - 1].key}`)?.roc_auc ?? 0;
    return { tier: t.label, gain: current - previous };
  });
  const morning = TIERS.map((t) => ({ tier: t.label, before: get(`hgb__${t.key}`)?.roc_auc_before_9am ?? null, after: get(`hgb__${t.key}`)?.roc_auc_after_9am ?? null }));
  const info = TIER_METRICS.find((m) => m.value === metric);
  const mainAxis = niceAxis([...tierRows.flatMap((r) => [r.hgb, r.lr]), baseline?.[metric]]);
  const gainAxis = niceAxis(gains.map((g) => g.gain), 5, [0]);
  const morningAxis = niceAxis(morning.flatMap((r) => [r.before, r.after]));
  const leakyGap = (f) => (get(`${f}__${LEAKY.key}`)?.roc_auc ?? NaN) - (get(`${f}__t4_weather`)?.roc_auc ?? NaN);
  const labels = TIERS.map((t) => t.label);
  const padded = (extra = {}) => categoryAxis({ offset: true, ...extra });

  return slide("tiers", "Tiers", "What each kind of information adds",
    "Models are fitted on cumulative tiers: the schedule alone, then what has happened at PIT today, then the inbound aircraft, then the weather. Every feature is cut at two hours before departure.",
    h("div", { class: "controls" }, selectControl("Metric", metric, TIER_METRICS, (v) => { state.tierMetric = v; rerender("tiers"); })),
    card({
      title: `${info.label} by tier`,
      subtitle: `The grey line is the hour × carrier baseline (${fixed(baseline?.[metric])}).`,
      legendItems: [FAMILY.hgb, FAMILY.lr, FAMILY.baseline],
      table: dataTable([
        { label: "Tier", value: (r) => r.tier },
        { label: FAMILY.hgb.label, value: (r) => fixed(r.hgb), numeric: true },
        { label: FAMILY.lr.label, value: (r) => fixed(r.lr), numeric: true },
        { label: "Baseline", value: () => fixed(baseline?.[metric]), numeric: true },
      ], tierRows),
      config: () => ({
        type: "line",
        data: { labels, datasets: [
          line(FAMILY.hgb.label, tierRows.map((r) => r.hgb), FAMILY.hgb.color),
          line(FAMILY.lr.label, tierRows.map((r) => r.lr), FAMILY.lr.color),
          reference(FAMILY.baseline.label, baseline?.[metric], labels.length, FAMILY.baseline.color),
        ] },
        options: baseOptions({ x: padded(), y: axis(mainAxis), ends: ["Boosted trees", "Logistic regression", "Baseline"] }),
      }),
    }),
    h("div", { class: "grid cols-2" },
      card({
        title: "ROC-AUC gained by adding each tier (boosted trees)",
        subtitle: "The first bar is the gain over the baseline; each next bar is the gain over the tier before.",
        height: 260,
        table: dataTable([
          { label: "Tier added", value: (r) => r.tier },
          { label: "ROC-AUC gain", value: (r) => signed(r.gain), numeric: true },
        ], gains),
        config: () => ({
          type: "bar",
          data: { labels, datasets: [{ label: "ROC-AUC gain", data: gains.map((g) => g.gain), backgroundColor: token("--series-1"), borderRadius: 4, maxBarThickness: 24 }] },
          options: { ...baseOptions({ x: categoryAxis(), y: axis(gainAxis), value: (v) => signed(v) }),
            layout: { padding: { top: 20 } },
            plugins: { ...baseOptions({ value: (v) => signed(v) }).plugins, valueLabels: { format: (v) => signed(v) } } },
        }),
      }),
      card({
        title: "Morning flights are harder (boosted trees, ROC-AUC)",
        subtitle: "AUC within each subset. Before 09:00 little has happened at PIT yet and many aircraft have no inbound leg.",
        height: 260,
        legendItems: [{ label: "09:00 and later", color: "--ordinal-3" }, { label: "Before 09:00", color: "--ordinal-1" }],
        table: dataTable([
          { label: "Tier", value: (r) => r.tier },
          { label: "Before 09:00", value: (r) => fixed(r.before), numeric: true },
          { label: "09:00 and later", value: (r) => fixed(r.after), numeric: true },
        ], morning),
        config: () => ({
          type: "line",
          data: { labels, datasets: [
            line("09:00 and later", morning.map((r) => r.after), "--ordinal-3"),
            line("Before 09:00", morning.map((r) => r.before), "--ordinal-1"),
          ] },
          options: baseOptions({ x: padded(), y: axis(morningAxis), ends: ["09:00 and later", "Before 09:00"] }),
        }),
      })),
    h("div", { class: "grid cols-2" },
      tile("Leaky control vs honest model, boosted trees", signed(leakyGap("hgb")), { hint: "ROC-AUC a model would gain by (illegally) using information from after the cutoff" }),
      tile("Leaky control vs honest model, logistic regression", signed(leakyGap("lr")), { hint: "Same comparison; the size of the leak these timing rules prevent" })),
    card({
      title: "All models on the test months",
      subtitle: "CI = 95% interval of the ROC-AUC gain over the baseline, resampling whole days.",
      table: dataTable([
        { label: "Model", value: (r) => modelLabel(r.model) },
        { label: "ROC-AUC", value: (r) => fixed(r.roc_auc), numeric: true },
        { label: "PR-AUC", value: (r) => fixed(r.pr_auc), numeric: true },
        { label: "Brier", value: (r) => fixed(r.brier), numeric: true },
        { label: "Log loss", value: (r) => fixed(r.log_loss), numeric: true },
        { label: "Monthly SD", value: (r) => fixed(r.roc_auc_fold_sd), numeric: true },
        { label: "Gain CI", value: (r) => (r.d_roc_auc_lo == null ? "" : `${fixed(r.d_roc_auc_lo)} to ${fixed(r.d_roc_auc_hi)}`), numeric: true },
      ], rows),
    }));
}

P.registerSection({ id: "tiers", render: renderTiers });
})(window.Presentation);
