(function (P) {
"use strict";
const registry = new Map();
const states = new Map();
const cleanups = new Map();
const { h, notice, destroyCharts, flushCharts } = P.shared;
let started = false;
let themeBeforePrint;

function freeze(value) {
  if (value && typeof value === "object" && !Object.isFrozen(value)) {
    Object.values(value).forEach(freeze);
    Object.freeze(value);
  }
  return value;
}
// Exports are immutable to all sections, including their nested arrays.
Object.defineProperty(P, "data", { value: freeze(window.DASHBOARD_DATA), enumerable: true });
P.getSectionState = (id, defaults = {}) => {
  if (!states.has(id)) states.set(id, { ...defaults });
  return states.get(id);
};
P.registerSection = ({ id, render }) => {
  if (typeof id !== "string" || !/^[a-z][a-z0-9-]*$/.test(id)) throw new Error(`Invalid section ID: ${id}`);
  if (registry.has(id)) throw new Error(`Duplicate presentation section ID: ${id}`);
  if (typeof render !== "function") throw new Error(`Section ${id} needs a render(context) function`);
  registry.set(id, render);
};
P.orderedSections = () => {
  const seen = new Set();
  const entries = P.config.sections.filter(entry => {
    if (seen.has(entry.id)) throw new Error(`Duplicate configured section ID: ${entry.id}`);
    seen.add(entry.id);
    if (!["main", "appendix"].includes(entry.placement)) throw new Error(`Invalid placement for ${entry.id}`);
    if (!Number.isFinite(entry.minutes) || entry.minutes < 0) throw new Error(`Invalid minutes for ${entry.id}`);
    return entry.enabled !== false;
  });
  // Config order is retained within each placement; appendix always follows main.
  return [...entries.filter(e => e.placement === "main"), ...entries.filter(e => e.placement === "appendix")];
};
function cleanup(id) {
  const root = document.getElementById(id);
  if (root) destroyCharts(root);
  for (const dispose of cleanups.get(id) ?? []) {
    try { dispose(); } catch (error) { console.error(`Section ${id} cleanup failed`, error); }
  }
  cleanups.delete(id);
  P.shared.discardCharts(id);
}
function renderSection(entry) {
  const { id } = entry;
  const disposers = [];
  cleanups.set(id, disposers);
  const context = Object.freeze({
    id, data: P.data, shared: P.shared, components: P.components, metrics: P.metrics,
    state: P.getSectionState(id),
    rerender: () => P.rerender(id),
    onCleanup: dispose => {
      if (typeof dispose !== "function") throw new Error("onCleanup requires a function");
      disposers.push(dispose);
    },
    charts: Object.freeze({
      register: (canvas, config) => P.shared.queueChart(canvas, config, id),
      cleanup: () => { const root = document.getElementById(id); if (root) destroyCharts(root); },
    }),
  });
  let node;
  P.currentSection = id;
  try {
    if (!registry.has(id)) throw new Error(`No renderer registered for ${id}; check script order in index.html`);
    node = registry.get(id)(context);
    if (!(node instanceof HTMLElement) || node.tagName !== "SECTION") throw new Error("render(context) must return a section DOM element");
  } catch (error) {
    cleanup(id);
    console.error(`Presentation section ${id} failed`, error);
    node = h("section", { class: "slide section-error", role: "alert" },
      h("h2", null, `Section unavailable: ${id}`), notice(error.message, true));
  } finally {
    P.currentSection = null;
  }
  node.id = id;
  node.classList.add("slide");
  if (entry.placement === "appendix") node.classList.add("appendix");
  const meta = h("div", { class: "section-meta" },
    entry.placement === "appendix" ? "Appendix · " : "",
    entry.presenter ? `Presenter: ${entry.presenter} · ` : "",
    `${entry.minutes} min`);
  (node.querySelector("header") ?? node).append(meta);
  return node;
}
P.rerender = id => {
  const entry = P.orderedSections().find(e => e.id === id);
  if (!entry) return;
  const old = document.getElementById(id);
  if (!old) return;
  cleanup(id);
  old.replaceWith(renderSection(entry));
  flushCharts();
};
function toolbar(entries) {
  const sum = placement => entries.filter(e => e.placement === placement).reduce((n, e) => n + e.minutes, 0);
  const printOptions = h("select", { onchange: e => {
    P.config.printAppendix = e.target.value === "all";
    document.documentElement.dataset.printAppendix = String(P.config.printAppendix);
  } },
    h("option", { value: "main", selected: !P.config.printAppendix }, "Print main presentation"),
    h("option", { value: "all", selected: P.config.printAppendix }, "Print main + appendix"));
  return h("aside", { class: "presentation-toolbar", "aria-label": "Presentation controls" },
    h("span", { class: "speaking-time" }, `Speaking time: ${sum("main")} min main · ${sum("appendix")} min appendix`),
    h("div", { class: "editing-controls controls" },
      h("label", null, "PDF contents", printOptions),
      h("button", { type: "button", class: "reset", onclick: () => window.print() }, "Print / Save PDF"),
      h("button", { type: "button", class: "reset", onclick: () => {
        const dark = getComputedStyle(document.documentElement).colorScheme === "dark";
        document.documentElement.dataset.theme = dark ? "light" : "dark";
        P.renderAll();
      } }, "Theme")));
}
P.renderAll = () => {
  const app = document.getElementById("app");
  const entries = P.orderedSections();
  for (const id of cleanups.keys()) cleanup(id);
  destroyCharts();
  document.documentElement.dataset.printAppendix = String(P.config.printAppendix);
  if (!P.data) {
    app.replaceChildren(notice("Could not load ../UI/public/data/data.js. Run uv run python scripts/10_export_dashboard.py after selection and evaluation, then reload.", true));
    return;
  }
  app.replaceChildren(toolbar(entries), ...entries.map(renderSection));
  flushCharts();
};
P.start = async () => {
  if (started) return;
  started = true;
  // Plain script elements support file://. Explicit config order is awaited;
  // authored files are never fetched or evaluated as text.
  const loadErrors = [];
  for (const contribution of P.config.contributions ?? []) {
    if (contribution.style) {
      const link = h("link", { rel: "stylesheet", href: contribution.style });
      document.head.append(link);
    }
    try {
      await new Promise((resolve, reject) => {
        const script = h("script", { src: contribution.script });
        script.onload = resolve;
        script.onerror = () => reject(new Error(`Could not load contribution: ${contribution.script}`));
        document.body.append(script);
      });
    } catch (error) { loadErrors.push(error.message); console.error(error); }
  }
  P.renderAll();
  if (loadErrors.length) document.getElementById("app").prepend(notice(loadErrors.join(" "), true));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => P.renderAll());
  addEventListener("beforeprint", () => {
    themeBeforePrint = document.documentElement.getAttribute("data-theme");
    document.documentElement.dataset.theme = "light";
    P.renderAll();
  });
  addEventListener("afterprint", () => {
    if (themeBeforePrint == null) document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", themeBeforePrint);
    P.renderAll();
  });
};
})(window.Presentation);
