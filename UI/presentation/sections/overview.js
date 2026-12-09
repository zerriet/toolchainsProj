(function (P) {
"use strict";
const D = P.data;
const { fixed, percent, compact, signed, HEADLINE, LEAKY_HGB, h, slide, tile, notice } = P.shared;
const state = P.getSectionState("overview", {});
const rerender = (id) => P.rerender(id);
function renderOverview() {
  const m = D.meta;
  const row = (model) => D.summary_binary.find((r) => r.model === model);
  const best = row(HEADLINE), baseline = row("baseline"), leaky = row(LEAKY_HGB);

  return slide("overview", "Overview", "Headline result",
    "The best honest model against the simple baseline, on every test flight.",
    h("div", { class: "box", style: "display: flex; flex-wrap: wrap; align-items: flex-end; gap: 1.5rem; padding: 1.5rem" },
      h("div", null,
        h("div", { style: "font-size: 0.875rem; color: var(--text-secondary)" }, "ROC-AUC of the best honest model (boosted trees, all four tiers)"),
        h("div", { class: "hero-number" }, fixed(best?.roc_auc))),
      h("div", { style: "padding-bottom: 0.5rem; font-size: 0.875rem; color: var(--text-secondary)" },
        `vs ${fixed(baseline?.roc_auc)} for the hour × carrier baseline. Gain `,
        h("strong", { style: "color: var(--text-primary)" }, signed(best && baseline ? best.roc_auc - baseline.roc_auc : null)),
        best?.d_roc_auc_lo != null ? ` (95% CI ${fixed(best.d_roc_auc_lo)} to ${fixed(best.d_roc_auc_hi)}, resampling whole days)` : "")),
    h("div", { class: "grid cols-4" },
      tile("Test flights", compact(m.n_flights), { hint: `${m.n_months} months, ${m.test_months[0]} to ${m.test_months[1]}` }),
      tile("Departed 15+ min late", percent(m.late_rate), { hint: "share of test flights" }),
      tile("Month-to-month spread", `± ${fixed(best?.roc_auc_fold_sd)}`, { hint: "SD of the headline model's monthly AUC" }),
      tile("Leaky control", fixed(leaky?.roc_auc), { hint: `${signed(leaky && best ? leaky.roc_auc - best.roc_auc : null)} if the 2-hour cutoff were ignored` })),
    m.n_months < 20 && notice(`This export covers ${m.n_months} test months. The team's reported results use 20 (2025-01 to 2026-08), so absolute numbers here can differ slightly.`));
}

P.registerSection({ id: "overview", render: renderOverview });
})(window.Presentation);
