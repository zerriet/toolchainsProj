import Chart from "chart.js/auto";
import { fixed, percent } from "./format.js";
import { valueLabels, endLabels, crosshair } from "./chart-plugins.js";

export const token = (name) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim();
Chart.register(valueLabels, endLabels, crosshair);
const live = new Map();

// JSON holds only chart data/options. Restore the original display callbacks here.
function hydrate(source, key) {
  const config = structuredClone(source);
  for (const scale of Object.values(config.options.scales)) {
    const samples = scale.ticks?.callback?.tickSamples;
    if (samples) {
      const sample = samples[0];
      const decimals = sample.includes(".")
        ? sample.split(".")[1].replace("%", "").length
        : 0;
      scale.ticks.callback = sample.includes("%")
        ? (v) => percent(v, decimals)
        : (v) => Number(v).toFixed(decimals);
    }
  }
  const plugins = config.options.plugins;
  if (["xr-models-0", "xr-tiers-0", "xr-llm-0"].includes(key))
    plugins.valueLabels = { format: (v) => fixed(v) };
  const callbacks = (plugins.tooltip.callbacks = {});
  callbacks.title = (items) => (items.length ? items[0].label : "");
  // Horizontal bars (indexAxis "y") carry their value on x; parsed.y is the row index.
  const valueAxis = config.options.indexAxis === "y" ? "x" : "y";
  callbacks.label = (item) => `${fixed(item.parsed[valueAxis])}  ${item.dataset.label}`;
  if (key === "over-time-1")
    callbacks.label = (item) =>
      `${percent(item.parsed.y)}  ${item.dataset.label}`;
  if (key === "explore-0" || key === "explore-1") {
    plugins.tooltip.filter = (item) => item.dataset.label !== "";
    callbacks.title = (items) =>
      items.length
        ? key === "explore-0"
          ? `False-alarm rate ${items[0].parsed.x.toFixed(2)}`
          : `Predicted ${percent(items[0].parsed.x)}`
        : "";
    callbacks.label = (item) =>
      `${key === "explore-0" ? `${(item.parsed.y * 100).toFixed(0)}% caught` : `${percent(item.parsed.y)} late`}  ${item.dataset.label}`;
  }
  return config;
}
export function renderChart(canvas, source) {
  const key = canvas.dataset.chart;
  live.get(key)?.destroy();
  live.set(key, new Chart(canvas, hydrate(source, key)));
}
export function resizeChart(key) {
  live.get(key)?.resize();
}
