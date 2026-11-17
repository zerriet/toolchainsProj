(function (P) {
"use strict";
const D = P.data;
const { fixed, percent, count, HEADLINE, LEAKY_HGB, h, slide, line } = P.shared;
const { counts } = P.metrics;
const state = P.getSectionState("considerations", {});
const rerender = (id) => P.rerender(id);
function renderConsiderations() {
  const get = (model) => D.summary_binary.find((r) => r.model === model);
  const best = get(HEADLINE), leaky = get(LEAKY_HGB);
  const multi = D.summary_multiclass;
  const mBest = multi?.find((r) => r.model === HEADLINE);
  const monthly = D.fold_metrics_binary.filter((r) => r.model === HEADLINE).map((r) => r.roc_auc);
  const settings = D.pipeline?.manifest?.settings;
  const ranked = (D.selection?.candidates ?? []).filter((c) => c.model === "hgb").sort((a, b) => a.log_loss - b.log_loss);
  const tie = ranked.length >= 10 ? fixed(ranked[9].log_loss - ranked[0].log_loss, 4) : null;
  const shares = mBest
    ? [["Under 15 min", mBest["share_under 15"], "--ordinal-1"], ["15–59 min", mBest["share_15-59"], "--ordinal-2"], ["60+ min", mBest["share_60+"], "--ordinal-3"]]
    : null;

  const option = (status, kind, head, body, extra) => h("div", { class: `option ${kind}` },
    h("span", { class: `chip ${kind}` }, status), h("h4", null, head), h("p", null, body), extra);

  const featured = h("div", { class: "box consider featured" },
    h("div", { class: "num" }, "1"),
    h("div", null,
      h("h3", null, "Classification, not regression"),
      h("p", { class: "why-line" }, "What should the model predict: the delay in minutes, late or not, or a few delay bands?"),
      h("div", { class: "grid cols-3 options" },
        option("Dropped", "dropped", "Regression on minutes",
          "Tried first. It barely beat always predicting the median delay: most flights leave on time, and a few are very late."),
        option("Chosen", "chosen", "Binary: 15+ min late",
          `The standard BTS on-time definition (DepDel15). Gives a probability people can act on. Best ROC-AUC ${fixed(best?.roc_auc)}.`),
        option("Also tested", "tested", "Three classes",
          mBest
            ? `Under 15 / 15–59 / 60+ min. Same ranking for 15+ (AUC ${fixed(mBest.roc_auc_late15)}), and it adds a 60+ estimate: AUC ${fixed(mBest["roc_auc_60+"])}, PR-AUC ${fixed(mBest["pr_auc_60+"])} against a ${percent(mBest["share_60+"])} base rate.`
            : "Under 15 / 15–59 / 60+ min. Run scripts/05_evaluate.py --task multiclass to show its results.",
          shares && h("div", null,
            h("div", { class: "share-bar" }, shares.map(([, v, c]) => h("span", { style: `width: ${v * 100}%; background: var(${c})` }))),
            h("div", { class: "share-labels" }, shares.map(([label, v]) => h("span", null, `${label} ${percent(v)}`)))))),
      h("p", { class: "why-line" }, "Result: binary is the headline. The three-class model loses nothing on the binary question (its P(15+) has correlation 0.995 with the binary model's) and is kept as an extension.")));

  const items = [
    ["No peeking past the cutoff",
      `Features use only what was public at T − 2 h: events count ${settings?.realtime_lag_minutes_assumed ?? 10} min after they happen, and weather reports may be at most ${settings?.weather_max_age_minutes_assumed ?? 180} min old.`,
      `A deliberately leaky control model shows what a leak would do: ROC-AUC ${fixed(leaky?.roc_auc)} instead of ${fixed(best?.roc_auc)}.`],
    ["Time order, not a shuffled split",
      "Rolling monthly folds with an expanding window. A training row counts only if its label was known before the first cutoff of the test month.",
      `A shuffled split puts later days into training. Monthly AUC ranged from ${fixed(Math.min(...monthly))} to ${fixed(Math.max(...monthly))}, so one test period would not be enough.`],
    ["Who is a prediction target",
      "Operated PIT departures, diverted flights included. Cancelled flights still count as airport traffic, but are not targets.",
      "Cancelled inbound legs show as \"overdue\" at the cutoff, and a tail-swap filter that used actual times became a flag: both would otherwise leak the outcome."],
    ["Choosing settings without the test set",
      `Settings chosen on 2024 only, by mean monthly log loss. The grid was widened when the best setting sat on its edge.`,
      tie ? `The ten best tree settings lie within ${tie} of each other, so the choice barely matters. Disclosure: the test months were scored after both rounds.` : "Disclosure: the test months were scored after both selection rounds."],
    ["A baseline to beat, and two model families",
      "An hour × carrier baseline sets the bar. Logistic regression (linear) and boosted trees (nonlinear) each use the same four tiers.",
      "A small neural network checked why trees win: nonlinearity is the gain (+0.031 AUC over LR), and trees still edge it by 0.005."],
    ["Preprocessing inside each fold",
      "The stored table has no scaling, imputation or missing indicators. They are fitted on each fold's training rows only.",
      "Otherwise statistics from the test months would shape the training data."],
    ["Honest uncertainty",
      "Flights on the same day are not independent (one storm delays many), so confidence intervals resample whole days.",
      "We also report the month-to-month spread, not just one pooled number."],
    ["Scope: PIT departures only",
      "One airport keeps the inbound and weather features specific and checkable.",
      "Training on all airports was tried and gave the same AUC (0.827 vs 0.824)."],
  ];
  return slide("considerations", "Key considerations", "Decisions that shaped the results",
    "The choices that matter most for whether the numbers can be trusted, what we tried, and why we settled where we did.",
    featured,
    h("div", { class: "grid cols-2" }, items.map(([head, what, why], i) =>
      h("div", { class: "box consider" },
        h("div", { class: "num" }, String(i + 2)),
        h("div", null, h("h3", null, head), h("p", null, what), h("p", { class: "why-line" }, why))))));
}

P.registerSection({ id: "considerations", render: renderConsiderations });
})(window.Presentation);
