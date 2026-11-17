// Results presentation: all numbers come from the verified dashboard export.
// Historical and sampled experiment constants are intentionally excluded.
(function (P) {
"use strict";
const D = P.data;
const { fixed, signed, percent, count, TIERS, FAMILY, HEADLINE, HEADLINE_LR, LEAKY_HGB, h, token, slide, notice, dataTable, card, niceAxis, axis, categoryAxis, baseOptions, line, reference } = P.shared;

const row = (model) => D.summary_binary.find((r) => r.model === model);
const mrow = (model) => (D.summary_multiclass || []).find((r) => r.model === model);
const LEAK_COLOR = "--series-4";

// Provenance for every data component, shown with the team's evidence component.
const evidence = (meta) => P.components.evidence(meta);
const period = () => `${D.meta.test_months[0]} to ${D.meta.test_months[1]} (${D.meta.n_months} monthly folds, rolling origin)`;
const flights = () => `${count(D.meta.n_flights)} test flights, ${percent(D.meta.late_rate)} late`;
const bullets = (items) => h("ul", { class: "xr-points" }, items.map(([lead, text]) => h("li", null, h("strong", null, lead), " ", text)));
const step = (label, ...body) => h("div", { class: "xr-step" }, h("div", { class: "kicker" }, label), ...body);
const big = (value, color) => h("div", { class: "hero-number", style: color ? `color: var(${color})` : null }, value);

// Horizontal bar values live on x; shared baseOptions defaults to vertical charts.
function horizontalOptions(a) {
  const options = baseOptions({ x: axis(a), y: categoryAxis() });
  options.indexAxis = "y";
  options.layout = { padding: { right: 44 } };
  options.plugins.valueLabels = { format: (v) => fixed(v) };
  options.plugins.tooltip.callbacks.label = (item) => `${fixed(item.parsed.x)}  ${item.dataset.label}`;
  return options;
}

// 1 · Every displayed model belongs to the verified exported cohort. ---------
function renderModels() {
  const definitions = [
    { id: "baseline", name: FAMILY.baseline.label, color: FAMILY.baseline.color },
    { id: HEADLINE_LR, name: FAMILY.lr.label, color: FAMILY.lr.color },
    { id: "mlp", name: "MLP, 3-seed ensemble", color: "--series-7" },
    { id: HEADLINE, name: FAMILY.hgb.label, color: FAMILY.hgb.color },
  ];
  const models = definitions.map(m => ({ ...m, ...row(m.id) })).filter(m => Number.isFinite(m.roc_auc));
  const winner = [...models].sort((a, b) => b.roc_auc - a.roc_auc)[0];
  const a = niceAxis(models.map(m => m.roc_auc), 5, [0.65]);
  const columns = [
    { label: "Model", value: m => m.name },
    { label: "ROC-AUC", value: m => fixed(m.roc_auc), numeric: true },
    { label: "PR-AUC", value: m => fixed(m.pr_auc), numeric: true },
    { label: "Brier", value: m => fixed(m.brier), numeric: true },
  ];
  const mlp = row("mlp"), lr = row(HEADLINE_LR);
  return slide("xr-models", "Results · late ≥ 15 min", `Best ROC-AUC in this export: ${winner?.name ?? "Unspecified"}`,
    "All displayed metrics use the same exported test flights. Model families use the four honest information tiers.",
    !D.meta.unified && notice("This export predates the unified run. Regenerate results with scripts/11_sync_results.py before using this presentation.", true),
    !mlp && notice("Aligned MLP results are not available yet; no historical MLP values are substituted."),
    h("div", { class: "grid cols-2 xr-split xr-current-models" },
      card({ title: "Current cohort: test ROC-AUC by model", subtitle: "Higher is better. 0.5 is chance.", height: 280,
        table: dataTable(columns, models),
        config: () => ({ type: "bar", data: { labels: models.map(m => m.name), datasets: [{ label: "ROC-AUC",
          data: models.map(m => m.roc_auc), backgroundColor: models.map(m => token(m.color)), borderRadius: 4, maxBarThickness: 34 }] },
          options: horizontalOptions(a) }),
      }),
      h("div", { class: "box" }, dataTable(columns, models),
        h("p", { class: "xr-current-conclusion" }, winner
          ? `${winner.name} has the highest displayed ROC-AUC (${fixed(winner.roc_auc)}).`
          : "No model ROC-AUC values were exported."),
        mlp && lr && h("p", null, `MLP vs logistic regression: ${signed(mlp.roc_auc - lr.roc_auc)} ROC-AUC, measured on these same flights.`),
        D.mlp?.extra && h("p", null, `MLP exceeds LR in ${D.mlp.extra.months_mlp_beats_lr} of ${D.mlp.extra.months} months; trees exceed MLP in ${D.mlp.extra.months_trees_beat_mlp}.`))),
    evidence({ source: "results/binary and results/mlp; exact flight/outcome alignment checked by the exporter",
      period: period(), n: flights(), metrics: "ROC-AUC and PR-AUC (higher is better), Brier score (lower is better); MLP averages predictions from three seeds" }));
}

// 2 · What the data did: tiers and the leaky control -----------------------
function renderTiers() {
  const base = row("baseline"), leaky = row(LEAKY_HGB);
  const labels = [...TIERS.map((t) => t.label.replace(" aircraft", "")), "Leaky"];
  const hgb = [...TIERS.map((t) => row(`hgb__${t.key}`)?.roc_auc ?? null), leaky?.roc_auc ?? null];
  const lr = [...TIERS.map((t) => row(`lr__${t.key}`)?.roc_auc ?? null), null];
  const inboundGain = hgb[2] - hgb[1], weatherGain = hgb[3] - hgb[2];
  const a = niceAxis([...hgb, ...lr, base.roc_auc], 5);
  return slide("xr-tiers", "Results · late ≥ 15 min", "The inbound aircraft carries most of the gain",
    "Tiers are added one at a time; every feature is cut at two hours before departure.",
    h("div", { class: "grid cols-2 xr-split" },
      card({
        title: "ROC-AUC as each tier is added",
        subtitle: `Grey line: hour × carrier baseline (${fixed(base.roc_auc)}). Last bar: a deliberately leaky model that ignores the cutoff.`,
        height: 330,
        legendItems: [FAMILY.hgb, FAMILY.lr, { label: "Leaky control (ignores cutoff)", color: LEAK_COLOR }, FAMILY.baseline],
        table: dataTable([
          { label: "Tier", value: (r) => r.tier },
          { label: "Boosted trees", value: (r) => fixed(r.hgb), numeric: true },
          { label: "Logistic regression", value: (r) => fixed(r.lr), numeric: true },
        ], labels.map((tier, i) => ({ tier, hgb: hgb[i], lr: lr[i] }))),
        config: () => ({
          type: "bar",
          data: { labels, datasets: [
            { label: "Boosted trees", data: hgb, backgroundColor: hgb.map((_, i) => token(i === hgb.length - 1 ? LEAK_COLOR : FAMILY.hgb.color)), borderRadius: 4, maxBarThickness: 40 },
            { label: "Logistic regression", data: lr, backgroundColor: token(FAMILY.lr.color), borderRadius: 4, maxBarThickness: 40 },
            { type: "line", ...reference("Baseline", base.roc_auc, labels.length, FAMILY.baseline.color) },
          ] },
          options: { ...baseOptions({ x: categoryAxis(), y: axis(a) }),
            layout: { padding: { top: 22 } },
            plugins: { ...baseOptions({}).plugins, valueLabels: { format: (v) => fixed(v) } } },
        }),
      }),
      h("div", { class: "xr-steps" },
        step("1 · Setup", h("p", null, "Add tiers one at a time: schedule → PIT today → inbound aircraft → weather. Logistic regression and boosted trees at each step.")),
        step("2 · Result", big(signed(inboundGain), FAMILY.hgb.color),
          h("p", null, `from tier 3, the inbound aircraft: is the plane that will fly this flight already late? Delays travel with the plane. Weather adds only ${signed(weatherGain)}.`)),
        step("3 · Leaky control", big(fixed(leaky.roc_auc), LEAK_COLOR),
          h("p", null, `ignoring the 2-hour cutoff would inflate AUC by ${fixed(leaky.roc_auc - hgb[3], 2)}: the size of the leak our timing rules prevent.`)))),
    evidence({ source: "results/binary/summary.csv (scripts/05_evaluate.py)", period: period(), n: flights(), metrics: "ROC-AUC of boosted trees and logistic regression on cumulative tiers; leaky control ignores the 2-hour cutoff" }));
}

// 3 · Three classes ---------------------------------------------------------
function renderClasses() {
  if (!D.summary_multiclass) return slide("xr-classes", "Results · three classes", "Three classes", null, notice("Three-class results were not exported. Run scripts/05_evaluate.py --task multiclass, then scripts/10_export_dashboard.py."));
  const labels = TIERS.map((t) => t.label.replace(" aircraft", ""));
  const severe = TIERS.map((t) => mrow(`hgb__${t.key}`)?.["roc_auc_60+"] ?? null);
  const mid = TIERS.map((t) => mrow(`hgb__${t.key}`)?.["roc_auc_15-59"] ?? null);
  const base = mrow("baseline"), lr = mrow(HEADLINE_LR), hgb = mrow(HEADLINE);
  const a = niceAxis([...severe, ...mid, base["roc_auc_60+"], base["roc_auc_15-59"]], 5);
  return slide("xr-classes", "Results · three classes", "Three classes: a 15+ estimate and a 60+ min warning",
    `Under 15 / 15–59 / 60+ minutes: ${percent(base["share_under 15"])}, ${percent(base["share_15-59"])} and ${percent(base["share_60+"])} of test flights.`,
    h("div", { class: "grid cols-2 xr-split" },
      card({
        title: "Boosted trees, one-vs-rest ROC-AUC by tier",
        subtitle: "Dashed lines: the hour × carrier baseline for each class.",
        height: 320,
        legendItems: [{ label: "60+ min", color: "--ordinal-3" }, { label: "15–59 min", color: "--ordinal-1" }],
        table: dataTable([
          { label: "Tier", value: (r) => r.tier },
          { label: "60+ min", value: (r) => fixed(r.severe), numeric: true },
          { label: "15–59 min", value: (r) => fixed(r.mid), numeric: true },
        ], labels.map((tier, i) => ({ tier, severe: severe[i], mid: mid[i] }))),
        config: () => ({
          type: "line",
          data: { labels, datasets: [
            line("60+ min", severe, "--ordinal-3"),
            line("15–59 min", mid, "--ordinal-1"),
            { ...reference("Baseline, 60+", base["roc_auc_60+"], labels.length, "--ordinal-3", 1), borderDash: [6, 4] },
            { ...reference("Baseline, 15–59", base["roc_auc_15-59"], labels.length, "--ordinal-1", 1), borderDash: [6, 4] },
          ] },
          options: baseOptions({ x: categoryAxis({ offset: true }), y: axis(a), ends: ["60+ min", "15–59 min"] }),
        }),
      }),
      h("div", { class: "xr-steps" },
        step("Exported 15+ comparison", big(fixed(hgb.roc_auc_late15)), h("p", null, `three-class P(15+) ROC-AUC; binary model ROC-AUC ${fixed(row(HEADLINE)?.roc_auc)}. The export does not include their prediction correlation.`)),
        step("Plus severity", h("p", null, "Binary treats a 20-minute and a 3-hour delay alike; this model also gives P(60+ min).")),
        h("div", { class: "box" }, dataTable([
          { label: "60+ min delays", value: (r) => r.metric },
          { label: "Baseline", value: (r) => r.base, numeric: true },
          { label: "LR", value: (r) => r.lr, numeric: true },
          { label: "Trees", value: (r) => h("strong", null, r.trees), numeric: true },
        ], [
          { metric: "ROC-AUC", base: fixed(base["roc_auc_60+"]), lr: fixed(lr["roc_auc_60+"]), trees: fixed(hgb["roc_auc_60+"]) },
          { metric: "PR-AUC", base: fixed(base["pr_auc_60+"], 2), lr: fixed(lr["pr_auc_60+"], 2), trees: fixed(hgb["pr_auc_60+"], 2) },
        ])),
        h("p", { class: "evidence slice-note" }, `Random PR-AUC = ${fixed(base["share_60+"])}, the share of 60+ flights.`))),
    evidence({ source: "results/multiclass/summary.csv (scripts/05_evaluate.py --task multiclass)", period: period(), n: flights(), metrics: "one-vs-rest ROC-AUC and PR-AUC per class; random PR-AUC equals the class share" }),
    D.multiclass?.binary_correlation != null && notice(`Correlation of three-class P(15+) with the binary prediction on these same flights: ${fixed(D.multiclass.binary_correlation)}.`));
}

// 4 · Full-cohort LLM inference; partial/sampled results are never substituted. --
function renderLlm() {
  const heading = "LLM on the same test flights";
  if (!D.llm || D.llm.cohort?.sha256 !== D.meta.cohort?.sha256) {
    return slide("xr-llm", "Results · LLM extension", heading, null,
      notice("Full-cohort LLM evaluation is pending. Historical and sampled LLM scores are excluded; no comparison is published until every test flight has a result."),
      evidence({ source: "results/llm (full-cohort run pending)", period: period(), n: flights(), metrics: "ROC-AUC; inference must complete on the full reference cohort before scoring" }));
  }
  const llms = D.llm.summary.filter(r => r.llm_model && !r.model.includes("@"));
  const rows = [
    { ...row("baseline"), label: FAMILY.baseline.label, color: FAMILY.baseline.color },
    { ...row(HEADLINE_LR), label: FAMILY.lr.label, color: FAMILY.lr.color },
    ...(row("mlp") ? [{ ...row("mlp"), label: "MLP, 3-seed ensemble", color: "--series-7" }] : []),
    { ...row(HEADLINE), label: FAMILY.hgb.label, color: FAMILY.hgb.color },
    ...llms.map(r => ({ ...r, label: `${r.llm_model}, ${r.k} examples, thinking ${r.think}`, color: "--series-3" })),
  ];
  const captions = llms.map(r => `${r.llm_model}: ROC-AUC ${fixed(r.roc_auc)}; 95% CI ${fixed(r.roc_auc_lo)}–${fixed(r.roc_auc_hi)}`).join(". ");
  const a = niceAxis(rows.map(r => r.roc_auc), 5, [0.5]);
  return slide("xr-llm", "Results · LLM extension", heading,
    "Local Gemma receives the honest tabular features and returns a probability. The fixed zero-example, thinking-off setting is evaluated on every reference test flight.",
    card({ title: `ROC-AUC on all ${count(D.meta.n_flights)} test flights`,
      subtitle: `${captions}. Intervals resample whole days.`, height: 320,
      table: dataTable([
        { label: "Model", value: r => r.label },
        { label: "ROC-AUC", value: r => fixed(r.roc_auc), numeric: true },
        { label: "95% CI", value: r => r.roc_auc_lo == null ? "Unspecified" : `${fixed(r.roc_auc_lo)} to ${fixed(r.roc_auc_hi)}`, numeric: true },
        { label: "Flights", value: () => count(D.meta.n_flights), numeric: true },
      ], rows),
      config: () => ({ type: "bar", data: { labels: rows.map(r => r.label), datasets: [{ label: "ROC-AUC",
        data: rows.map(r => r.roc_auc), backgroundColor: rows.map(r => token(r.color)), borderRadius: 4, maxBarThickness: 34 }] },
        options: horizontalOptions(a) }),
    }),
    notice("The fixed LLM setting was informed by the earlier exploratory study. This is a full-cohort evaluation, not a new independent model-selection experiment. Unparsed replies use the training class rate and remain in the cohort."),
    D.llm_multiclass && h("div", { class: "box" }, h("h3", null, "Full-cohort 60+ minute delay comparison"),
      dataTable([
        { label: "Model", value: r => r.llm_model || r.model },
        { label: "ROC-AUC, 60+", value: r => fixed(r["roc_auc_60+"]), numeric: true },
        { label: "Flights", value: r => count(r.n), numeric: true },
      ], D.llm_multiclass.summary.filter(r => !r.model.includes("@")))),
    evidence({ source: "results/llm and results/llm_multiclass; cohort identity checked against trained-model predictions",
      period: period(), n: flights(), metrics: "ROC-AUC with day-bootstrap 95% intervals; all compared rows use the same flight IDs and outcomes" }));
}

P.registerSection({ id: "xr-models", render: renderModels });
P.registerSection({ id: "xr-tiers", render: renderTiers });
P.registerSection({ id: "xr-classes", render: renderClasses });
P.registerSection({ id: "xr-llm", render: renderLlm });
})(window.Presentation);
