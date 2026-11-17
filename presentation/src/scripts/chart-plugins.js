import { token } from "./charts.js";
const valueLabels = {
  id: "valueLabels",
  afterDatasetsDraw(chart, _args, opts) {
    if (!opts || !opts.format) return;
    const { ctx } = chart;
    const horizontal = chart.options.indexAxis === "y";
    ctx.save();
    ctx.fillStyle = token("--text-secondary");
    ctx.font = "12px system-ui, -apple-system, sans-serif";
    chart.getDatasetMeta(0).data.forEach((bar, i) => {
      const value = chart.data.datasets[0].data[i];
      if (value == null) return;
      const text = opts.format(value);
      if (horizontal) {
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(text, bar.x + 6, bar.y);
      } else {
        ctx.textAlign = "center";
        ctx.textBaseline = "bottom";
        ctx.fillText(text, bar.x, Math.min(bar.y, bar.base) - 4);
      }
    });
    ctx.restore();
  },
};
// Direct labels at the right end of each line, in a text token. Two labels that would
// overlap are both dropped (the legend and tooltip carry them), never stacked.
const endLabels = {
  id: "endLabels",
  afterDatasetsDraw(chart, _args, opts) {
    if (!opts?.labels) return;
    const ends = [];
    chart.data.datasets.forEach((ds, i) => {
      const meta = chart.getDatasetMeta(i);
      for (let k = ds.data.length - 1; k >= 0; k--) {
        const v = ds.data[k];
        if (v != null && (typeof v !== "object" || v.y != null)) {
          ends.push({
            text: opts.labels[i],
            x: meta.data[k].x,
            y: meta.data[k].y,
          });
          break;
        }
      }
    });
    ends.sort((a, b) => a.y - b.y);
    const clear = ends.filter(
      (e, j) =>
        !(j > 0 && e.y - ends[j - 1].y < 14) &&
        !(j < ends.length - 1 && ends[j + 1].y - e.y < 14),
    );
    const { ctx } = chart;
    ctx.save();
    ctx.fillStyle = token("--text-secondary");
    ctx.font = "12px system-ui, -apple-system, sans-serif";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    for (const e of clear) if (e.text) ctx.fillText(e.text, e.x + 8, e.y);
    ctx.restore();
  },
};
// Vertical hairline at the hovered x on index-mode charts.
const crosshair = {
  id: "crosshair",
  afterDatasetsDraw(chart) {
    if (
      chart.options.interaction?.mode !== "index" ||
      chart.config.type !== "line"
    )
      return;
    const active = chart.tooltip?.getActiveElements?.() ?? [];
    if (!active.length) return;
    const { ctx, chartArea } = chart;
    const x = active[0].element.x;
    ctx.save();
    ctx.strokeStyle = token("--axis");
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, chartArea.top);
    ctx.lineTo(x, chartArea.bottom);
    ctx.stroke();
    ctx.restore();
  },
};

export { valueLabels, endLabels, crosshair };
