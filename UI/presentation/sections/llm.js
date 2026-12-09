(function (P) {
"use strict";
const D = P.data;
const { fixed, percent, count, FAMILY, HEADLINE, HEADLINE_LR, modelLabel, unitAxis, h, slide, notice, dataTable, card, axis, categoryAxis, title, baseOptions, line, reference } = P.shared;
const { brier } = P.metrics;
const state = P.getSectionState("llm", {});
const rerender = (id) => P.rerender(id);
// LLM sizes take categorical slots 3-7 in a fixed order; slots 1-2 and grey already mean trees, LR, baseline.
const LLM_COLORS = ["--series-3", "--series-4", "--series-5", "--series-6", "--series-7"];
const REFERENCES = [
  { key: HEADLINE, label: FAMILY.hgb.label, color: FAMILY.hgb.color },
  { key: HEADLINE_LR, label: FAMILY.lr.label, color: FAMILY.lr.color },
  { key: "baseline", label: FAMILY.baseline.label, color: FAMILY.baseline.color },
];
const interval = (r) => (r.roc_auc_lo == null ? "" : `${fixed(r.roc_auc_lo)} to ${fixed(r.roc_auc_hi)}`);

function renderLlm() {
  const intro = "Local Gemma models get the same honest features as the trees, written as CSV rows, plus a few labelled example flights from the months before, and return a probability. They are compared on the same flights.";
  const heading = "Can a general LLM rank delay risk without training?";
  if (!D.llm) {
    return slide("llm", "LLM", heading, intro,
      notice(h("span", null, "No LLM results were exported. Run ", h("code", null, "uv run python scripts/08_llm_icl.py --test --models gemma4:26b"), " (needs Ollama), then ", h("code", null, "scripts/10_export_dashboard.py"), ".")));
  }
  const llm = D.llm;
  const main = llm.summary.filter((r) => !r.model.includes("@"));
  const thinking = llm.summary.filter((r) => r.model.includes("@think_subset") && r.llm_model && r.think !== "off");
  const references = REFERENCES.map((ref) => ({ ...ref, row: main.find((r) => r.model === ref.key) })).filter((r) => r.row);
  const runs = main.filter((r) => r.llm_model && r.think === "off");
  const sizes = [...new Set(runs.map((r) => r.llm_model))];
  const shots = [...new Set(runs.map((r) => r.k))].sort((a, b) => a - b);
  const flights = main[0]?.n ?? 0;
  const colorOf = (i) => LLM_COLORS[i % LLM_COLORS.length];

  return slide("llm", "LLM", heading, intro,
    llm.test_run && notice(h("span", null, "These are results from a ", h("strong", null, "test run"), ` (${count(flights)} flights, from `, h("code", null, llm.source), "). With so few flights the intervals span almost everything and the trained models can score a perfect 1.0 by chance: use this section to check the plumbing, not to compare models."), true),
    card({
      title: "ROC-AUC against the number of examples in the prompt (thinking off)",
      subtitle: `${count(flights)} test flights. Horizontal lines: trained models on the same flights.`,
      height: 320,
      legendItems: [
        ...sizes.map((s, i) => ({ label: s, color: colorOf(i) })),
        ...references.map((r) => ({ label: `${r.label} (${fixed(r.row.roc_auc)})`, color: r.color })),
        { label: "Chance (0.5)", color: "--axis" },
      ],
      table: dataTable([
        { label: "Model", value: (r) => (r.llm_model ? `${r.llm_model}, ${r.k} examples` : modelLabel(r.model)) },
        { label: "ROC-AUC", value: (r) => fixed(r.roc_auc), numeric: true },
        { label: "95% CI", value: interval, numeric: true },
        { label: "Brier", value: (r) => fixed(r.brier), numeric: true },
        { label: "Flights", value: (r) => count(r.n), numeric: true },
      ], main),
      config: () => ({
        type: "line",
        data: {
          labels: shots.map(String),
          datasets: [
            ...sizes.map((s, i) => line(s, shots.map((k) => runs.find((r) => r.llm_model === s && r.k === k)?.roc_auc ?? null), colorOf(i))),
            ...references.map((r) => reference(r.label, r.row.roc_auc, shots.length, r.color)),
            reference("chance", 0.5, shots.length, "--axis", 1),
          ],
        },
        options: baseOptions({
          x: categoryAxis({ offset: true, title: title("Examples in the prompt") }),
          y: axis(unitAxis),
          label: (v) => `${v} examples`,
        }),
      }),
    }),
    thinking.length > 0 && card({
      title: "Thinking budget (subset of flights)",
      subtitle: "Thinking on means the model may reason for up to the stated number of tokens before answering.",
      table: dataTable([
        { label: "Model", value: (r) => r.llm_model },
        { label: "Examples", value: (r) => String(r.k), numeric: true },
        { label: "Thinking", value: (r) => `${r.think} tokens` },
        { label: "ROC-AUC", value: (r) => fixed(r.roc_auc), numeric: true },
        { label: "Seconds per flight", value: (r) => fixed(r.sec_per_pred, 1), numeric: true },
        { label: "Flights", value: (r) => count(r.n), numeric: true },
      ], thinking),
    }),
    card({
      title: "Cost and reply quality (thinking off)",
      table: dataTable([
        { label: "Model", value: (r) => r.llm_model },
        { label: "Examples", value: (r) => String(r.k), numeric: true },
        { label: "Seconds per flight", value: (r) => fixed(r.sec_per_pred, 2), numeric: true },
        { label: "Unparsed replies", value: (r) => percent(r.unparsed ?? 0, 0), numeric: true },
      ], runs),
    }));
}

P.registerSection({ id: "llm", render: renderLlm });
})(window.Presentation);
