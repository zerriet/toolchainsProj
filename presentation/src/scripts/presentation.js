import configs from "../chart-data/charts.json";
import time from "../chart-data/time.json";
import { fixed, percent, count, signed, modelLabel } from "./format.js";

let chartModule;
const charts = () => (chartModule ??= import("./charts.js"));
const canvases = [...document.querySelectorAll("canvas[data-chart]")];
const drawn = new Set();
async function draw(canvas) {
  const key = canvas.dataset.chart;
  if (drawn.has(key)) return;
  drawn.add(key);
  try {
    (await charts()).renderChart(canvas, configs[key]);
  } catch (error) {
    drawn.delete(key);
    const card = canvas.closest("figure");
    card.querySelector(".chart").style.display = "none";
    card.querySelector(".table-wrap").parentElement.style.display = "";
    card.querySelector(".toggle").style.display = "none";
    card.querySelector(".legend")?.style.setProperty("display", "none");
    console.error(error);
  }
}
const observer = new IntersectionObserver(
  (entries) => {
    for (const entry of entries)
      if (entry.isIntersecting) {
        draw(entry.target);
        observer.unobserve(entry.target);
      }
  },
  { rootMargin: "600px" },
);
canvases.forEach((canvas) => observer.observe(canvas));
// Prime the local chart module so printing can initialize all remaining charts synchronously.
charts();
window.addEventListener("beforeprint", () => {
  for (const canvas of canvases) {
    if (!drawn.has(canvas.dataset.chart)) draw(canvas);
  }
});

document.addEventListener("click", async (event) => {
  const button = event.target.closest("button.toggle");
  if (!button) return;
  const card = button.closest("figure");
  const box = card.querySelector(".chart");
  const table = card.querySelector(".table-wrap").parentElement;
  const showingTable = box.style.display !== "none";
  box.style.display = showingTable ? "none" : "";
  table.style.display = showingTable ? "" : "none";
  const legend = card.querySelector(".legend");
  if (legend) legend.style.display = showingTable ? "none" : "";
  button.textContent = showingTable ? "Show chart" : "Show table";
  if (!showingTable) {
    await draw(box.querySelector("canvas"));
    (await charts()).resizeChart(box.querySelector("canvas").dataset.chart);
  }
});

// Update existing HTML nodes instead of replacing a section and its controls.
function tableRows(tbody, rows) {
  const numeric = [...(tbody.rows[0]?.cells ?? [])].map(
    (cell) => cell.className,
  );
  const fragment = document.createDocumentFragment();
  for (const values of rows) {
    const tr = document.createElement("tr");
    values.forEach((value, i) => {
      const td = document.createElement("td");
      td.className = numeric[i] || "";
      td.textContent = value;
      tr.append(td);
    });
    fragment.append(tr);
  }
  tbody.replaceChildren(fragment);
}
function resetChartViews(section) {
  for (const button of section.querySelectorAll("button.toggle")) {
    const card = button.closest("figure");
    card.querySelector(".chart").style.display = "";
    card.querySelector(".table-wrap").parentElement.style.display = "none";
    card.querySelector(".legend")?.style.setProperty("display", "");
    button.textContent = "Show table";
  }
}
const overTime = document.getElementById("over-time");
overTime.querySelector("select").addEventListener("change", async (event) => {
  const next = time[event.target.value];
  resetChartViews(overTime);
  overTime.querySelector("figure h3").textContent = next.title;
  tableRows(overTime.querySelector("tbody"), next.rows);
  configs["over-time-0"] = next.chart;
  (await charts()).renderChart(overTime.querySelector("canvas"), next.chart);
  drawn.add("over-time-0");
});

const explore = document.getElementById("explore");
const selects = [...explore.querySelectorAll("select")];
const keys = ["from", "to", "carrier", "band", "inbound", "weather", "first"];
const defaults = selects.map((select) => select.value);
const curveGrid = explore.querySelector(".grid.cols-2");
const tiles = [...explore.querySelectorAll(".tile")];
const errorNotice = document.createElement("div");
errorNotice.className = "notice warning";
errorNotice.hidden = true;
curveGrid.before(errorNotice);
let worker;
let request = 0;
function describe() {
  const parts = [];
  parts.push(
    selects[0].value === defaults[0] && selects[1].value === defaults[1]
      ? "all test months"
      : `${selects[0].selectedOptions[0].text} to ${selects[1].selectedOptions[0].text}`,
  );
  if (selects[2].value !== "all") parts.push(`carrier ${selects[2].value}`);
  if (selects[3].value !== "all")
    parts.push(selects[3].selectedOptions[0].text);
  if (selects[4].value !== "all")
    parts.push(`inbound: ${selects[4].selectedOptions[0].text}`);
  if (selects[5].value !== "all")
    parts.push(`weather: ${selects[5].selectedOptions[0].text}`);
  if (selects[6].value !== "all")
    parts.push(
      selects[6].value === "yes"
        ? "first flight of the day"
        : "not the first flight of the day",
    );
  return `Slice shown: ${parts.join(", ")}.`;
}
function update() {
  if (!worker) {
    worker = new Worker(new URL("./explore.worker.js", import.meta.url), {
      type: "module",
    });
    worker.onmessage = async ({ data }) => {
      if (data.id !== request) return;
      explore.removeAttribute("aria-busy");
      errorNotice.hidden = !data.error;
      if (data.error) {
        errorNotice.textContent = data.error;
        return;
      }
      const s = data.result;
      resetChartViews(explore);
      explore.querySelector(".slice-note").textContent = describe();
      const values = [
        count(s.n),
        percent(s.best?.posRate),
        fixed(s.best?.rocAuc),
        fixed(s.best?.prAuc),
      ];
      tiles.forEach(
        (tile, i) => (tile.querySelector(".value").textContent = values[i]),
      );
      tiles[0].querySelector(".hint").textContent =
        `${percent(s.n / s.total)} of all test flights`;
      tiles[1].querySelector(".hint").textContent =
        `${count(s.positives)} flights`;
      tiles[3].querySelector(".hint").textContent =
        `chance level = late share (${percent(s.best?.posRate)})`;
      const delta = tiles[2].querySelector(".delta");
      delta.hidden = s.best?.rocAuc == null || s.base?.rocAuc == null;
      const good = s.best?.rocAuc >= s.base?.rocAuc;
      delta.textContent = `${good ? "▲" : "▼"} ${signed(s.best?.rocAuc - s.base?.rocAuc)} vs baseline`;
      delta.style.color = `var(${good ? "--success-text" : "--critical"})`;
      curveGrid.style.display = s.tooFew ? "none" : "";
      errorNotice.hidden = !s.tooFew;
      if (s.tooFew)
        errorNotice.textContent = `⚠ This slice has ${count(s.n)} flights (${count(s.positives)} late). Metrics on fewer than 200 flights or 10 late flights are too noisy to read, so the curves are hidden.`;
      tableRows(
        explore.querySelector(":scope > figure tbody"),
        Object.keys(s.metrics).map((m) => [
          modelLabel(m),
          fixed(s.metrics[m].rocAuc),
          fixed(s.metrics[m].prAuc),
          fixed(s.metrics[m].brier),
          fixed(s.metrics[m].logLoss),
        ]),
      );
      if (!s.curves) return;
      const cards = [...curveGrid.querySelectorAll("figure")];
      const { roc, cal, calAxis } = s.curves;
      tableRows(
        cards[0].querySelector("tbody"),
        roc.map((r) => [
          r.name,
          fixed(s.metrics[r.key]?.rocAuc),
          String(r.points.length),
        ]),
      );
      tableRows(
        cards[1].querySelector("tbody"),
        cal.flatMap((r) =>
          r.points.map((p) => [
            r.name,
            percent(p.predicted),
            percent(p.observed),
            count(p.n),
          ]),
        ),
      );
      [...cards[0].querySelectorAll(".legend li")].forEach(
        (li, i) =>
          (li.lastChild.textContent = `${roc[i].name} (${fixed(s.metrics[roc[i].key]?.rocAuc)})`),
      );
      const rocConfig = structuredClone(configs["explore-0"]);
      roc.forEach((r, i) => (rocConfig.data.datasets[i + 1].data = r.points));
      const calConfig = structuredClone(configs["explore-1"]);
      cal.forEach(
        (r, i) =>
          (calConfig.data.datasets[i + 1].data = r.points.map((p) => ({
            x: p.predicted,
            y: p.observed,
          }))),
      );
      calConfig.data.datasets[0].data = [
        { x: calAxis.min, y: calAxis.min },
        { x: calAxis.max, y: calAxis.max },
      ];
      for (const axis of Object.values(calConfig.options.scales)) {
        axis.min = calAxis.min;
        axis.max = calAxis.max;
        axis.ticks.stepSize = calAxis.step;
      }
      configs["explore-0"] = rocConfig;
      configs["explore-1"] = calConfig;
      const module = await charts();
      // Ignore a stale asynchronous chart update after a newer filter request.
      if (data.id !== request) return;
      cards.forEach((card, i) => {
        module.renderChart(
          card.querySelector("canvas"),
          i ? calConfig : rocConfig,
        );
        drawn.add(`explore-${i}`);
      });
    };
    worker.onerror = () => {
      explore.removeAttribute("aria-busy");
      errorNotice.hidden = false;
      errorNotice.textContent =
        "Could not calculate this slice. Reload to try again.";
    };
  }
  explore.setAttribute("aria-busy", "true");
  worker.postMessage({
    id: ++request,
    filters: Object.fromEntries(keys.map((key, i) => [key, selects[i].value])),
  });
}
selects.forEach((select) => select.addEventListener("change", update));
explore.querySelector(".reset").addEventListener("click", () => {
  selects.forEach((select, i) => (select.value = defaults[i]));
  update();
});
