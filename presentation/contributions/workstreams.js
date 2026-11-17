(function (P) {
  "use strict";
  const { h, html, slide } = P.shared;
  const panel = (label, title, text) => h("article", { class: "box ws-panel" },
    h("span", { class: "ws-label" }, label), h("h3", null, title), h("p", null, text));
  const callout = (label, text) => h("aside", { class: "ws-decision" },
    h("strong", null, label), h("p", null, text));
  const source = text => h("p", { class: "ws-source" }, `Implementation & decision record: ${text}`);
  function register(id, number, title, lede, body) {
    const names = {
      infrastructure: "Infrastructure",
      "data-preparation": "Data preparation",
      baselines: "Baselines",
      "machine-learning": "Machine learning",
    };
    P.registerSection({ id, render: () => {
      const section = slide(id, `How we worked as a team · ${number}`, names[id] || title, lede, ...body());
      if (names[id]) section.querySelector("header .title").after(h("h3", { class: "ws-subheading" }, title));
      return section;
    } });
  }

  register("workstreams", "Overview", "Four workstreams. One shared prediction task.",
    "We split responsibilities around clear handoffs so data preparation, baseline experiments and model development could progress in parallel.", () => [
      h("figure", { class: "ws-diagram", "aria-label": "Workstream dependencies: infrastructure enables data preparation, which supplies shared features to baselines and machine learning. Both feed a common evaluation." },
        html(`<svg class="ws-connectors" viewBox="0 0 1000 320" preserveAspectRatio="none" aria-hidden="true">
          <defs><marker id="ws-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 L10 5 L0 10 Z" fill="currentColor"/></marker></defs>
          <path d="M630 160 H665 V75 H730" fill="none" stroke="currentColor" stroke-width="2" marker-end="url(#ws-arrow)"/>
          <path d="M270 160 H360" fill="none" stroke="currentColor" stroke-width="2" marker-end="url(#ws-arrow)"/>
          <path d="M630 160 H665 V245 H730" fill="none" stroke="currentColor" stroke-width="2" marker-end="url(#ws-arrow)"/>
        </svg>`),
        h("div", { class: "ws-node ws-infra" }, h("span", { class: "ws-label" }, "01 · Foundation"), h("h3", null, "Infrastructure"), h("p", null, "Locked environment, downloaders and shared interfaces")),
        h("div", { class: "ws-node ws-data" }, h("span", { class: "ws-label" }, "02 · Shared inputs"), h("h3", null, "Data preparation"), h("p", null, "Validated flight and weather data; features at T − 2 h")),
        h("div", { class: "ws-node ws-baseline" }, h("span", { class: "ws-label" }, "03 · Reference points"), h("h3", null, "Baselines"), h("p", null, "Historical frequencies and LLM in-context learning")),
        h("div", { class: "ws-node ws-ml" }, h("span", { class: "ws-label" }, "04 · Learned relationships"), h("h3", null, "Machine learning"), h("p", null, "Logistic regression, MLP and boosted trees")),
        h("figcaption", null, "Shared features feed both experimental workstreams in parallel; both use the same monthly folds for comparison.")),
    ]);

  register("infrastructure", "Workstream 01 / 04", "Make every handoff reproducible.",
    "The infrastructure work gave teammates a consistent environment and a common contract between the data and modeling code.", () => [
      h("figure", { class: "infra-flow", "aria-label": "A shared environment, consistent datasets and clear interfaces collectively enable smooth team development and reproducibility with a few commands." },
        h("div", { class: "grid cols-3 infra-foundations" },
          panel("Environment", "One dependency lock", "uv.lock fixes dependency versions; uv sync gives every teammate the same Python environment with a simple setup."),
          panel("Dataset", "Same sources, same raw data", "Shared downloaders make setup easy and keep teammates on the same raw datasets from BTS, ASOS and OurAirports, using consistent sources and download settings."),
          panel("Handoff", "Clearly defined interfaces", "Agreed interfaces and data structures let teammates build components in parallel, with compatible inputs and outputs and no conflicting assumptions.")),
        h("div", { class: "infra-merge", "aria-hidden": "true" }, h("span"), h("span"), h("span")),
        h("div", { class: "infra-joint" }, "Together, these provide"),
        h("div", { class: "infra-split", "aria-hidden": "true" }),
        h("div", { class: "grid cols-2 infra-outcomes" },
          panel("Team outcome", "Smooth development within the team", "A common setup, shared datasets and compatible components let us work independently and bring our work together smoothly."),
          panel("Project outcome", "Reproducibility with a few commands", "The same environment, download settings and preparation pipeline make the workflow easy to rerun.")),
        h("figcaption", { class: "ws-command" },
          h("span", null, "Reproduce the setup and data pipeline:"),
          h("code", null, "uv sync"),
          h("code", null, "uv run python scripts/01_download.py"),
          h("code", null, "uv run python scripts/02_prepare_data.py"))),
    ]);

  register("data-preparation", "Workstream 02 / 04", "Define the target. Use information available at prediction time.",
    "We prepared BTS flight records and ASOS weather reports to predict departure delay using information available two hours before departure.", () => [
      h("div", { class: "prep-pipeline", "aria-label": "Data pipeline: validate raw BTS and ASOS records, clean and normalize them, generate four feature tiers, then publish the departure table." },
        h("div", { class: "prep-top" },
          panel("01 · Validation", "Check raw BTS + ASOS records", "Validate column types, required fields, value ranges and consistency. Identify duplicate and conflicting records before feature construction."),
          h("span", { class: "prep-arrow", "aria-hidden": "true" }, "→"),
          panel("02 · Cleaning", "Normalize records and timestamps", "Convert flight times to UTC; consolidate weather reports and quarantine conflicts. Retain cancelled legs as traffic inputs, then exclude cancelled departures from the final prediction targets.")),
        h("div", { class: "prep-down", "aria-hidden": "true" }, "↓"),
        h("section", { class: "prep-features", "aria-label": "Feature generation" },
          h("header", null, h("span", { class: "ws-label" }, "03 · Feature generation"),
            h("h3", null, "Turn flight records into prediction-time context"),
            h("p", null, "We added four types of context to help explain why a flight might be delayed.")),
          h("div", { class: "grid cols-2" },
            panel("Schedule", "Flight and traffic context", "When and where the flight departs, its airline, and how busy the airport is expected to be around departure."),
            panel("Airport activity", "Delays earlier in the day", "How the airport has been performing so far, including recent delays and flights still waiting to depart."),
            panel("Inbound aircraft", "Readiness of the incoming plane", "Where the aircraft is, whether it is already delayed, and how much turnaround time is planned."),
            panel("Weather", "Conditions at the airport", "Wind, visibility, rain and other weather conditions that could affect departure.")),
          callout("Available at prediction time", "All observed information is restricted to what could be available two hours before departure.")),
        h("div", { class: "prep-down", "aria-hidden": "true" }, "↓"),
        h("div", { class: "prep-output" }, h("strong", null, "One time-sorted departure table"),
          h("p", null, "One row per operated PIT departure, with features, signed delay in minutes and timing metadata. The modeling code derives the ≥15-minute label and fits imputation, encoding and scaling within each training fold."))),
    ]);

  register("baselines", "Workstream 03 / 04", "Start with history, then test learning from examples.",
    "We explored two reference approaches: historical delay rates and an LLM estimating delay probability from examples in its prompt.", () => [
      h("div", { class: "grid cols-2" },
        panel("Historical baseline · initial proposal", "A flight’s past delay rate", "Use historical records for each flight number to estimate delay probability. When a flight has no history, use the average delay rate for its route between the two cities."),
        panel("LLM baseline · in-context learning", "Examples → delay probability", "Provide examples of past flights and their outcomes in the prompt, then ask the LLM to estimate the probability that a specific flight will depart late.")),
      h("div", { class: "ws-fallback", "aria-label": "Proposed historical baseline fallback" },
        h("span", null, "Flight-number history"), h("span", { "aria-hidden": "true" }, "→"), h("span", null, "No history available?"), h("span", { "aria-hidden": "true" }, "→"), h("span", null, "Route average")),
    ]);

  register("machine-learning", "Workstream 04 / 04", "Does added complexity improve prediction?",
    "We chose three model families to compare a simple, interpretable starting point with approaches that capture more complex relationships.", () => [
      h("div", { class: "grid cols-3" },
        panel("Simple starting point", "Logistic regression", "A simple, interpretable machine learning baseline that estimates delay probability from the flight’s features."),
        panel("Nonlinear extension", "Small neural network · MLP", "An extension beyond logistic regression: hidden layers let the model learn nonlinear relationships between the inputs and delay risk."),
        panel("Tree-based model", "Gradient-boosted trees", "A strong fit for tabular flight and weather data. Trees capture thresholds and feature interactions; feature-importance analysis helps explain their predictions.")),
    ]);
})(window.Presentation);
