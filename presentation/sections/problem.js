(function (P) {
"use strict";
const D = P.data;
const { fixed, percent, count, monthLabel, TIERS, HEADLINE, h, html, slide, tile, axis, line } = P.shared;
const state = P.getSectionState("problem", {});
const rerender = (id) => P.rerender(id);
function renderIntro() {
  const m = D.meta;
  const summary = D.summary_binary;
  const best = summary.find((r) => r.model === HEADLINE);
  const tiers = [
    ["1", "Schedule", "carrier, destination, hour, weekday, month, slot traffic"],
    ["2", "PIT today", "how late departures have been today and in the last hour"],
    ["3", "Inbound aircraft", "is the plane here yet: arrived, airborne, overdue"],
    ["4", "Weather", "latest PIT report: wind, visibility, rain, snow, storms"],
  ];
  const tierRows = tiers.map(([n, name, detail], i) => {
    const y = 34 + i * 50;
    return `
      <rect x="40" y="${y}" width="560" height="40" rx="6" fill="var(--surface-1)" stroke="var(--border)"/>
      <rect x="40" y="${y}" width="4" height="40" rx="2" fill="var(--series-1)"/>
      <circle cx="68" cy="${y + 20}" r="11" fill="var(--series-1)"/>
      <text x="68" y="${y + 24}" text-anchor="middle" font-size="12" font-weight="600" fill="#fff">${n}</text>
      <text x="90" y="${y + 25}" font-size="14" font-weight="600" fill="var(--text-primary)">${name}</text>
      <text x="232" y="${y + 25}" font-size="12.5" fill="var(--text-secondary)">${detail}</text>`;
  }).join("");

  const svg = `
  <svg viewBox="0 0 1000 330" role="img" aria-label="Timeline: information known up to two hours before departure is used to predict whether the flight leaves 15 or more minutes late">
    <defs>
      <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z" fill="var(--text-primary)"/>
      </marker>
    </defs>
    <text x="40" y="20" font-size="12" letter-spacing="1" fill="var(--muted)">KNOWN AT PREDICTION TIME (FOUR CUMULATIVE TIERS)</text>
    ${tierRows}

    <rect x="630" y="34" width="330" height="190" rx="6" fill="var(--wash)" stroke="var(--axis)" stroke-dasharray="5 4"/>
    <text x="795" y="20" text-anchor="middle" font-size="12" letter-spacing="1" fill="var(--muted)">NOT YET KNOWN</text>
    <rect x="660" y="96" width="270" height="66" rx="8" fill="var(--surface-1)" stroke="var(--border)"/>
    <text x="795" y="122" text-anchor="middle" font-size="13" fill="var(--text-secondary)">Using anything from here is leakage.</text>
    <text x="795" y="142" text-anchor="middle" font-size="13" fill="var(--text-secondary)">A "leaky control" model measures the cost.</text>

    <line x1="40" y1="265" x2="960" y2="265" stroke="var(--axis)" stroke-width="2" marker-end="url(#arrow)"/>
    <text x="40" y="290" font-size="12" fill="var(--muted)">earlier that day</text>

    <line x1="615" y1="26" x2="615" y2="265" stroke="var(--text-primary)" stroke-width="2" stroke-dasharray="5 4"/>
    <circle cx="615" cy="265" r="6" fill="var(--text-primary)"/>
    <text x="615" y="290" text-anchor="middle" font-size="13" font-weight="600" fill="var(--text-primary)">T − 2 h</text>
    <text x="615" y="308" text-anchor="middle" font-size="12" fill="var(--text-secondary)">prediction made</text>

    <circle cx="830" cy="265" r="6" fill="var(--series-1)"/>
    <text x="830" y="290" text-anchor="middle" font-size="13" font-weight="600" fill="var(--text-primary)">T</text>
    <text x="830" y="308" text-anchor="middle" font-size="12" fill="var(--text-secondary)">scheduled departure</text>
    <rect x="830" y="250" width="60" height="10" fill="var(--critical)" opacity="0.8"/>
    <text x="860" y="244" text-anchor="middle" font-size="12" font-weight="600" fill="var(--text-primary)">≥ 15 min = late</text>
  </svg>`;

  const why = [
    ["Travelers", "Two hours out is when people decide when to leave for the airport, or whether a tight connection is at risk. A calibrated chance of delay, given early, is something they can act on."],
    ["Airport and airline operations", "Gates, crews and connections are planned hours ahead. Knowing which departures are likely to slip lets staff act before the delay spreads."],
    ["Which data is worth it", "Each tier costs effort to collect in real time. Adding tiers one at a time, with a strict cutoff, shows what each one honestly adds over the schedule alone."],
  ];

  return slide("problem", "What is the project", "Is your flight already late?",
    null,
    h("p", { class: "question" },
      "Two hours before a scheduled departure from Pittsburgh (PIT), can we predict whether the flight leaves at least 15 minutes late, and how much do airport conditions, the inbound aircraft and the weather add to the schedule alone?"),
    h("div", { class: "box timeline" }, html(svg)),
    h("div", { class: "grid cols-3 why" }, why.map(([head, text]) =>
      h("div", { class: "box" }, h("h3", null, head), h("p", null, text)))),
    h("div", { class: "grid cols-3" },
      tile("PIT departures that left 15+ min late", percent(m.late_rate), { hint: `${count(m.n_flights)} test flights, ${monthLabel(m.test_months[0])} to ${monthLabel(m.test_months[1])}` }),
      tile("Models compared", "2 families × 4 tiers", { hint: "boosted trees and logistic regression, plus an hour × carrier baseline and local LLMs" }),
      tile("Best honest ROC-AUC", fixed(best?.roc_auc), { hint: "boosted trees with all four tiers (details below)" })));
}

P.registerSection({ id: "problem", render: renderIntro });
})(window.Presentation);
