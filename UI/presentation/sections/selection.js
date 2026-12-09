(function (P) {
"use strict";
const D = P.data;
const { fixed, niceAxis, h, token, slide, notice, dataTable, selectControl, card, axis, title, baseOptions, line } = P.shared;
const { brier } = P.metrics;
const state = P.getSectionState("selection", { minLeaf: "200" });
const rerender = (id) => P.rerender(id);
// More leaves = a more complex tree = a darker step of one blue ramp (ordinal, validated).
const LEAVES = [{ value: 7, color: "--ordinal-1" }, { value: 15, color: "--ordinal-2" }, { value: 31, color: "--ordinal-3" }];

function renderSelection() {
  const intro = "Every candidate was trained on all months before each 2024 month and scored on that month (2024 only; the test months were never used). The criterion is the mean monthly log loss: lower is better.";
  if (!D.selection) {
    return slide("selection", "Selection", "How the settings were chosen", intro,
      notice(h("span", null, "No model-selection results were exported. Run ", h("code", null, "uv run python scripts/04_select.py"), ", then ", h("code", null, "scripts/10_export_dashboard.py"), ".")));
  }
  const minLeaf = state.minLeaf;
  const hgb = D.selection.candidates.filter((c) => c.model === "hgb");
  const lr = D.selection.candidates.filter((c) => c.model === "lr").sort((a, b) => a.log_loss - b.log_loss);
  const chosen = D.selection.chosen?.hgb;
  const rates = [...new Set(hgb.map((c) => c.learning_rate))].sort((a, b) => a - b);
  const trees = [...new Set(hgb.map((c) => c.max_iter))].sort((a, b) => a - b);
  const shown = hgb.filter((c) => String(c.min_samples_leaf) === minLeaf);
  const yAxis = niceAxis(shown.map((c) => c.log_loss));
  const ranked = [...hgb].sort((a, b) => a.log_loss - b.log_loss);
  const tieRange = ranked.length >= 10 ? ranked[9].log_loss - ranked[0].log_loss : null;
  const lossAt = (rate, t, leaves) => shown.find((c) => c.learning_rate === rate && c.max_iter === t && c.max_leaf_nodes === leaves)?.log_loss ?? null;
  const panelRows = (rate) => trees.map((t) => ({ trees: t, ...Object.fromEntries(LEAVES.map((l) => [l.value, lossAt(rate, t, l.value)])) }));

  const panel = (rate) => {
    const isChosen = chosen && chosen.learning_rate === rate && String(chosen.min_samples_leaf) === minLeaf;
    return card({
      title: `Boosted trees, learning rate ${rate}`,
      subtitle: "Mean 2024 log loss against the number of trees (same y-axis in both panels).",
      height: 280,
      legendItems: [...LEAVES.map((l) => ({ label: `${l.value} leaves`, color: l.color })), ...(isChosen ? [{ label: "chosen setting", ring: true }] : [])],
      table: dataTable([
        { label: "Trees", value: (r) => String(r.trees), numeric: true },
        ...LEAVES.map((l) => ({ label: `${l.value} leaves`, value: (r) => fixed(r[l.value], 4), numeric: true })),
      ], panelRows(rate)),
      config: () => {
        const datasets = LEAVES.map((l) => line(`${l.value} leaves`, trees.map((t) => ({ x: t, y: lossAt(rate, t, l.value) })), l.color));
        if (isChosen) {
          datasets.push({
            label: "chosen", data: [{ x: chosen.max_iter, y: lossAt(rate, chosen.max_iter, chosen.max_leaf_nodes) }],
            pointRadius: 8, pointHoverRadius: 8, pointBackgroundColor: "transparent", pointBorderColor: token("--text-primary"),
            pointBorderWidth: 1.5, showLine: false,
          });
        }
        const options = baseOptions({
          x: axis({ min: trees[0], max: trees[trees.length - 1], format: (v) => v }, {
            type: "linear", grid: { display: false },
            afterBuildTicks: (scale) => { scale.ticks = trees.map((value) => ({ value })); },
          }),
          y: axis({ ...yAxis, format: yAxis.format }),
          value: (v) => v.toFixed(4),
          extra: { interaction: { mode: "nearest", intersect: false }, layout: { padding: { left: 12, right: 12, top: 8 } } },
        });
        options.plugins.tooltip.callbacks.title = (items) => (items.length ? `${items[0].parsed.x} trees` : "");
        return { type: "line", data: { datasets }, options };
      },
    });
  };

  return slide("selection", "Selection", "How the settings were chosen", intro,
    h("div", { class: "controls" }, selectControl("Minimum flights per leaf", minLeaf, [{ value: "50", label: "50" }, { value: "200", label: "200" }], (v) => { state.minLeaf = v; rerender("selection"); })),
    h("div", { class: "grid cols-2" }, rates.map(panel)),
    tieRange !== null && notice(`The ten best settings lie within ${fixed(tieRange, 4)} of each other in mean log loss, far less than the month-to-month spread (${fixed(ranked[0].log_loss_sd, 3)}). Too few trees underfit and many large trees overfit, but among the top settings the choice makes no practical difference.`),
    h("div", { class: "grid cols-2" },
      card({
        title: "Ten best boosted-tree settings",
        table: dataTable([
          { label: "Rate", value: (c) => String(c.learning_rate), numeric: true },
          { label: "Leaves", value: (c) => String(c.max_leaf_nodes), numeric: true },
          { label: "Min leaf", value: (c) => String(c.min_samples_leaf), numeric: true },
          { label: "Trees", value: (c) => String(c.max_iter), numeric: true },
          { label: "Log loss", value: (c) => fixed(c.log_loss, 4), numeric: true },
        ], ranked.slice(0, 10)),
      }),
      card({
        title: "Logistic regression",
        table: dataTable([
          { label: "Regularisation C", value: (c) => String(c.C), numeric: true },
          { label: "Log loss", value: (c) => fixed(c.log_loss, 4), numeric: true },
          { label: "Brier", value: (c) => fixed(c.brier, 4), numeric: true },
        ], lr),
      })));
}

P.registerSection({ id: "selection", render: renderSelection });
})(window.Presentation);
