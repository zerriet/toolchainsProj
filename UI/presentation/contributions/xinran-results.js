// Results part of the presentation (Xinran Li): four models against the baseline,
// what each information tier adds, the three-class model, and the LLM comparison.
// Numbers come from the exported results (window.DASHBOARD_DATA) where they exist;
// the few that are not exported are constants below, each with its source.
(function (P) {
"use strict";
const D = P.data;
const { fixed, signed, percent, count, TIERS, FAMILY, HEADLINE, HEADLINE_LR, LEAKY_HGB, h, token, slide, notice, dataTable, card, niceAxis, axis, categoryAxis, baseOptions, line, reference } = P.shared;

const row = (model) => D.summary_binary.find((r) => r.model === model);
const mrow = (model) => (D.summary_multiclass || []).find((r) => r.model === model);
const LEAK_COLOR = "--series-4";

// Rounded values transcribed from the checked-in report, not from a local MLP run.
// Keep this entire comparison separate from dashboard exports, even if dates match:
// matching dates/counts alone does not establish identical evaluation flights.
const HISTORICAL_MODELS = {
  metadata: {
    source: "docs/modeling/MODELING_RESULTS.md, sections 1, 3.1 and 3.3 (rounded report values; underlying complete artifacts not available here)",
    period: "2025-01 to 2026-08 (20 monthly folds)",
    n: "70,055 test flights, as reported in section 1",
    metrics: "ROC-AUC (higher is better); Brier score (lower is better); MLP averages predictions from 3 seeds",
  },
  rows: [
    { name: "Hour × carrier baseline", roc_auc: 0.708, brier: 0.136 },
    { name: "Logistic regression", roc_auc: 0.793, brier: 0.117 },
    { name: "MLP, 3-seed ensemble", roc_auc: 0.823, brier: 0.101 },
    { name: "Boosted trees", roc_auc: 0.828, brier: 0.099 },
  ],
};
// Historical correlation, not measured again on the current export.
const MULTI_BINARY_CORR = 0.995;
// Andrew's historical LLM run (revisionHistory.md, R18–R19), independent of D.meta:
// 1,000 for the main comparison (50 per month), 100 for the thinking budget, 500 for three classes.
const LLM = {
  metadata: {
    source: "Andrew Liao; revisionHistory.md R18–R19; scripts/08_llm_icl.py and 09_llm_results.py (historical reported results)",
    period: "2025-01 to 2026-08 (20 test months)",
    n: "1,000 flights (50 per month) for the main comparison; 100 for the thinking budget; 500 for three classes",
    metrics: "ROC-AUC; the reported best-LLM 95% interval resamples whole days",
  },
  binary: [
    { label: "Hour × carrier baseline", value: 0.739, color: FAMILY.baseline.color },
    { label: "Best LLM: Gemma 4 26B, no examples", value: 0.785, lo: 0.751, hi: 0.820, color: "--series-3" },
    { label: "Logistic regression", value: 0.821, color: FAMILY.lr.color },
    { label: "Boosted trees", value: 0.866, color: FAMILY.hgb.color },
  ],
  thinking: [{ budget: "Off", auc: 0.709 }, { budget: "256 tokens", auc: 0.755 }, { budget: "1,024 tokens", auc: 0.792 }],
  severe: { llm: 0.721, trees: 0.849, baseline: 0.685 },
};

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

// 1 · Current export, then the separate documented 20-month comparison --------
function renderModels() {
  const models = [
    { name: FAMILY.baseline.label, type: "Reference", color: FAMILY.baseline.color, ...row("baseline") },
    { name: FAMILY.lr.label, type: "Linear", color: FAMILY.lr.color, ...row(HEADLINE_LR) },
    { name: FAMILY.hgb.label, type: "Nonlinear", color: FAMILY.hgb.color, ...row(HEADLINE) },
  ].filter(m => Number.isFinite(m.roc_auc));
  const winner = [...models].sort((a, b) => b.roc_auc - a.roc_auc)[0];
  const a = niceAxis(models.map((m) => m.roc_auc), 5, [0.65]);
  const columns = [
    { label: "Model", value: (m) => m.name },
    { label: "ROC-AUC", value: (m) => fixed(m.roc_auc), numeric: true },
    { label: "PR-AUC", value: (m) => fixed(m.pr_auc), numeric: true },
    { label: "Brier", value: (m) => fixed(m.brier), numeric: true },
  ];
  return slide("xr-models", "Results · late ≥ 15 min", `Best ROC-AUC in this export: ${winner?.name ?? "Unspecified"}`,
    "The current export compares the baseline, logistic regression and boosted trees. The documented MLP study is shown separately below.",
    h("div", { class: "xr-current-models" },
      h("div", { class: "grid cols-2 xr-split" },
        card({
          title: "Current export: test ROC-AUC by model",
          subtitle: "Higher is better. 0.5 is chance. Model families use all four honest tiers.",
          height: 260,
          table: dataTable(columns, models),
          config: () => ({
            type: "bar",
            data: { labels: models.map((m) => m.name), datasets: [{ label: "ROC-AUC", data: models.map((m) => m.roc_auc), backgroundColor: models.map((m) => token(m.color)), borderRadius: 4, maxBarThickness: 34 }] },
            options: horizontalOptions(a),
          }),
        }),
        h("div", { class: "box" },
          dataTable(columns, models),
          h("p", { class: "xr-current-conclusion" }, winner
            ? `${winner.name} has the highest displayed ROC-AUC (${fixed(winner.roc_auc)}) among the models in this export. This ranking does not include an MLP.`
            : "No model ROC-AUC values were exported."))),
      evidence({ source: "results/binary/summary.csv (scripts/05_evaluate.py), via the current dashboard export", period: period(), n: flights(), metrics: "ROC-AUC and PR-AUC (higher is better), Brier score (lower is better); all rows come from the exported binary summary" })),
    h("div", { class: "box xr-historical-models" },
      h("h3", null, "Separate documented study: 20-month model comparison"),
      notice("Historical report values, not recomputed results. Complete 20-month prediction and MLP artifacts were not available for this review. These values are never combined with the current export, even when its dates match."),
      dataTable([
        { label: "Model", value: (m) => m.name },
        { label: "Reported ROC-AUC", value: (m) => fixed(m.roc_auc), numeric: true },
        { label: "Reported Brier", value: (m) => fixed(m.brier), numeric: true },
      ], HISTORICAL_MODELS.rows),
      h("p", null, "That report finds the MLP above LR in all 20 months and trees above the MLP in 19 of 20 months. These statements describe the historical study only."),
      evidence(HISTORICAL_MODELS.metadata)));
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
    notice(`Separately, docs/modeling/MODELING_RESULTS.md section 3.2 reports a P(15+) correlation of ${fixed(MULTI_BINARY_CORR)} for the historical 2025-01 to 2026-08 study (70,055 flights). This correlation is not measured on the current export.`));
}

// 4 · LLM in-context learning (Andrew) --------------------------------------
function renderLlm() {
  const rows = LLM.binary;
  const a = niceAxis(rows.map((r) => r.value), 5, [0.5]);
  const bestLlm = rows.find((r) => r.lo != null && r.hi != null);
  return slide("xr-llm", "Results · LLM extension", "A general LLM beats the baseline, but trained models win",
    "Local Gemma 4 models (Ollama, temperature 0) get the same honest features as CSV rows, optionally with labelled example flights from earlier months, and return a probability. No training.",
    h("div", { class: "grid cols-2 xr-split" },
      card({
        title: "Historical LLM study: ROC-AUC on the same 1,000 sampled flights",
        subtitle: `50 flights per month across 20 months. Gemma 26B: ROC-AUC ${fixed(bestLlm.value)}; 95% CI ${fixed(bestLlm.lo)}–${fixed(bestLlm.hi)} (resampling whole days).`,
        height: 260,
        table: dataTable([
          { label: "Model", value: (r) => r.label },
          { label: "ROC-AUC", value: (r) => fixed(r.value), numeric: true },
          { label: "95% CI", value: (r) => (r.lo ? `${fixed(r.lo)} to ${fixed(r.hi)}` : ""), numeric: true },
        ], rows),
        config: () => ({
          type: "bar",
          data: { labels: rows.map((r) => r.label), datasets: [{ label: "ROC-AUC", data: rows.map((r) => r.value), backgroundColor: rows.map((r) => token(r.color)), borderRadius: 4, maxBarThickness: 34 }] },
          options: horizontalOptions(a),
        }),
      }),
      h("div", { class: "xr-steps" },
        bullets([
          ["Only the largest model beats the baseline:", "Gemma 26B reaches 0.785; the smallest (E2B) is at chance."],
          ["Examples did not help;", "thinking did: 26B rose from 0.709 to 0.792 with a 1,024-token budget (100 flights, wide intervals)."],
          ["60+ min delays:", `26B ${fixed(LLM.severe.llm)} vs trees ${fixed(LLM.severe.trees)} and baseline ${fixed(LLM.severe.baseline)} (500 flights).`],
          ["Takeaway:", "on structured tabular data, a small trained model is far better and far cheaper than prompting a general LLM."],
        ]),
        notice("Exploratory historical experiment: the best LLM setting was picked on these test flights. Trees/LR (0.866 / 0.821) were scored on that same 1,000-flight sample. This experiment is independent of the current dashboard export and is not a comparison against its full-cohort scores.", true))),
    evidence(LLM.metadata));
}

P.registerSection({ id: "xr-models", render: renderModels });
P.registerSection({ id: "xr-tiers", render: renderTiers });
P.registerSection({ id: "xr-classes", render: renderClasses });
P.registerSection({ id: "xr-llm", render: renderLlm });
})(window.Presentation);
