// Results part of the presentation (Xinran Li): four models against the baseline,
// what each information tier adds, the three-class model, and the LLM comparison.
// Numbers come from the exported results (window.DASHBOARD_DATA) where they exist;
// the few that are not exported are constants below, each with its source.
(function (P) {
"use strict";
const D = P.data;
const { fixed, signed, percent, count, TIERS, FAMILY, HEADLINE, HEADLINE_LR, LEAKY_HGB, h, token, slide, tile, notice, dataTable, card, niceAxis, axis, categoryAxis, baseOptions, line, reference } = P.shared;

const row = (model) => D.summary_binary.find((r) => r.model === model);
const mrow = (model) => (D.summary_multiclass || []).find((r) => r.model === model);
const MLP_COLOR = "--series-7";
const LEAK_COLOR = "--series-4";

// Not in the dashboard export: results/mlp/summary.csv (3-seed average, scripts/08_mlp.py).
const MLP = { roc_auc: 0.8231, pr_auc: 0.6361, brier: 0.1011, months_beats_lr: 20, months_trees_beat: 19 };
// Not exported: correlation of the three-class P(15+) with the binary model (docs/modeling/MODELING_RESULTS.md, 3.2).
const MULTI_BINARY_CORR = 0.995;
// Andrew's LLM run (revisionHistory.md, R19). Same test months, but a sample of flights:
// 1,000 for the main comparison (50 per month), 100 for the thinking budget, 500 for three classes.
const LLM = {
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

// 1 · Four models against the baseline -----------------------------------
function renderModels() {
  const base = row("baseline"), lr = row(HEADLINE_LR), hgb = row(HEADLINE);
  const models = [
    { name: FAMILY.baseline.label, type: "Reference", color: FAMILY.baseline.color, ...base },
    { name: FAMILY.lr.label, type: "Linear", color: FAMILY.lr.color, ...lr },
    { name: "Small neural net (MLP)", type: "Nonlinear", color: MLP_COLOR, ...MLP },
    { name: FAMILY.hgb.label, type: "Nonlinear", color: FAMILY.hgb.color, best: true, ...hgb },
  ];
  const a = niceAxis(models.map((m) => m.roc_auc), 5, [0.65]);
  return slide("xr-models", "Results · late ≥ 15 min", "Nonlinear models win; boosted trees are best",
    "Every model uses the same four honest tiers and is scored once on held-out test months it never saw in training or tuning.",
    h("div", { class: "grid cols-2 xr-split" },
      card({
        title: "Test ROC-AUC by model",
        subtitle: "Higher is better. 0.5 is chance.",
        height: 260,
        table: dataTable([
          { label: "Model", value: (m) => m.name },
          { label: "Type", value: (m) => m.type },
          { label: "ROC-AUC", value: (m) => fixed(m.roc_auc), numeric: true },
          { label: "PR-AUC", value: (m) => fixed(m.pr_auc), numeric: true },
          { label: "Brier", value: (m) => fixed(m.brier), numeric: true },
        ], models),
        config: () => ({
          type: "bar",
          data: { labels: models.map((m) => m.name), datasets: [{ label: "ROC-AUC", data: models.map((m) => m.roc_auc), backgroundColor: models.map((m) => token(m.color)), borderRadius: 4, maxBarThickness: 34 }] },
          options: { ...baseOptions({ x: axis(a), y: categoryAxis() }), indexAxis: "y",
            layout: { padding: { right: 44 } },
            plugins: { ...baseOptions({}).plugins, valueLabels: { format: (v) => fixed(v) } } },
        }),
      }),
      h("div", { class: "box" },
        dataTable([
          { label: "Model", value: (m) => (m.best ? h("strong", null, m.name) : m.name) },
          { label: "Type", value: (m) => m.type },
          { label: "ROC-AUC", value: (m) => (m.best ? h("strong", null, fixed(m.roc_auc)) : fixed(m.roc_auc)), numeric: true },
          { label: "PR-AUC", value: (m) => fixed(m.pr_auc), numeric: true },
          { label: "Brier", value: (m) => fixed(m.brier), numeric: true },
        ], models),
        bullets([
          ["Nonlinearity is the gain:", `the MLP beats logistic regression by ${fixed(MLP.roc_auc - lr.roc_auc, 2)} AUC, in all ${MLP.months_beats_lr} test months.`],
          ["Trees are best:", `${signed(hgb.roc_auc - base.roc_auc)} AUC over the baseline (95% CI ${fixed(hgb.d_roc_auc_lo)} to ${fixed(hgb.d_roc_auc_hi)}, resampling whole days), lowest Brier ${fixed(hgb.brier)}.`],
          ["Why trees win:", `they capture sharp thresholds and interactions (late inbound + short turnaround), and handle categories and missing values natively. Better than the MLP in ${MLP.months_trees_beat} of 20 months.`],
        ]))),
    evidence({ source: "results/binary/summary.csv (scripts/05_evaluate.py); MLP from results/mlp/summary.csv (scripts/08_mlp.py)", period: period(), n: flights(), metrics: "ROC-AUC and PR-AUC (higher is better), Brier score (lower is better); MLP is the average of 3 seeds; gain CI resamples whole days" }));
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
  return slide("xr-classes", "Results · three classes", "Three classes: same answer for 15+, plus a 60+ min warning",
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
        step("Nothing lost", big(fixed(MULTI_BINARY_CORR)), h("p", null, `correlation of its P(late ≥ 15) with the binary model; same ROC-AUC (${fixed(hgb.roc_auc_late15)}).`)),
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
    evidence({ source: "results/multiclass/summary.csv (scripts/05_evaluate.py --task multiclass); correlation from docs/modeling/MODELING_RESULTS.md, section 3.2", period: period(), n: flights(), metrics: "one-vs-rest ROC-AUC and PR-AUC per class; random PR-AUC equals the class share" }));
}

// 4 · LLM in-context learning (Andrew) --------------------------------------
function renderLlm() {
  const rows = LLM.binary;
  const a = niceAxis(rows.map((r) => r.value), 5, [0.5]);
  const t = niceAxis(LLM.thinking.map((r) => r.auc), 4, [0.65, 0.8]);
  return slide("xr-llm", "Results · LLM extension", "A general LLM beats the baseline, but trained models win",
    "Local Gemma 4 models (Ollama, temperature 0) get the same honest features as CSV rows, optionally with labelled example flights from earlier months, and return a probability. No training.",
    h("div", { class: "grid cols-2 xr-split" },
      card({
        title: "ROC-AUC on the same 1,000 test flights",
        subtitle: "50 flights per test month. Best LLM shown with its 95% interval (resampling whole days).",
        height: 260,
        table: dataTable([
          { label: "Model", value: (r) => r.label },
          { label: "ROC-AUC", value: (r) => fixed(r.value), numeric: true },
          { label: "95% CI", value: (r) => (r.lo ? `${fixed(r.lo)} to ${fixed(r.hi)}` : ""), numeric: true },
        ], rows),
        config: () => ({
          type: "bar",
          data: { labels: rows.map((r) => r.label), datasets: [{ label: "ROC-AUC", data: rows.map((r) => r.value), backgroundColor: rows.map((r) => token(r.color)), borderRadius: 4, maxBarThickness: 34 }] },
          options: { ...baseOptions({ x: axis(a), y: categoryAxis() }), indexAxis: "y",
            layout: { padding: { right: 44 } },
            plugins: { ...baseOptions({}).plugins, valueLabels: { format: (v) => fixed(v) } } },
        }),
      }),
      h("div", { class: "xr-steps" },
        bullets([
          ["Only the largest model beats the baseline:", "Gemma 26B reaches 0.785; the smallest (E2B) is at chance."],
          ["Examples did not help;", "thinking did: 26B rose from 0.709 to 0.792 with a 1,024-token budget (100 flights, wide intervals)."],
          ["60+ min delays:", `26B ${fixed(LLM.severe.llm)} vs trees ${fixed(LLM.severe.trees)} and baseline ${fixed(LLM.severe.baseline)} (500 flights).`],
          ["Takeaway:", "on structured tabular data, a small trained model is far better and far cheaper than prompting a general LLM."],
        ]),
        notice(`Exploratory: the best LLM setting was picked on these test flights, and trees/LR are scored on the same 1,000-flight sample (0.866 / 0.821), not the full test set (${fixed(row(HEADLINE).roc_auc)} / ${fixed(row(HEADLINE_LR).roc_auc)}).`, true))),
    evidence({ source: "Andrew Liao, scripts/08_llm_icl.py and 09_llm_results.py; numbers from revisionHistory.md R19", period: `${D.meta.test_months[0]} to ${D.meta.test_months[1]}, same test months as the trained models`, n: "1,000 flights (50 per month) for the main comparison; 100 for the thinking budget; 500 for three classes", metrics: "ROC-AUC with 95% intervals resampling whole days" }));
}

P.registerSection({ id: "xr-models", render: renderModels });
P.registerSection({ id: "xr-tiers", render: renderTiers });
P.registerSection({ id: "xr-classes", render: renderClasses });
P.registerSection({ id: "xr-llm", render: renderLlm });
})(window.Presentation);
