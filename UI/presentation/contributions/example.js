// Trusted repository code. Disabled in config.js. Copy this file for your section.
(function (P) {
"use strict";
// Small authored data lives here (or in an earlier ordinary script), never public/data/.
const metadata = {
  source: "Illustrative example authored for the contributor template; not experimental results",
  period: "Unspecified (illustrative)",
  n: "Unspecified (illustrative)",
  metrics: "Illustrative score on a 0–1 scale; no scientific interpretation",
};
const rows = [{ label: "Example A (illustrative)", value: 0.6 }, { label: "Example B (illustrative)", value: 0.7 }];

// Style 1: a simple content definition; no DOM or chart lifecycle code needed.
P.registerContentSection({
  id: "example", title: "Contribution template — illustrative only", metadata,
  content: [
    { type: "narrative", text: "Replace this text and all illustrative values with your own sourced material." },
    { type: "figure", src: "presentation/assets/example.svg", alt: "Two illustrative steps joined by an arrow",
      caption: "Illustrative local figure; replace with your own asset", metadata },
    { type: "table", title: "Small comparison — illustrative values", metadata,
      columns: [{ key: "label", label: "Example" }, { key: "value", label: "Illustrative score", numeric: true }], rows },
    { type: "metricCards", items: [{ label: "Illustrative score", value: "0.7", hint: "Example only" }], metadata },
    { type: "comparisonChart", title: "Illustrative comparison", metric: "Illustrative score", rows, metadata },
    { type: "failureCase", title: "Illustrative failure case", observed: "Example outcome", expected: "Example expectation",
      explanation: "Replace with a real, sourced case and its limitations.", metadata },
    { type: "custom", render: context => context.shared.h("div", { class: "example-layout" },
      context.components.narrative({ text: "Custom left column" }),
      context.components.narrative({ text: "Custom right column" })) },
  ],
});

// Style 2: a custom renderer with section-local state and shared components.
P.registerSection({ id: "example-custom", render(context) {
  const { h, slide } = context.shared;
  context.state.expanded ??= false;
  return slide(context.id, "Custom contribution", "Custom layout — illustrative only", null,
    context.components.evidence(metadata),
    h("div", { class: "example-layout" },
      context.components.narrative({ text: "A custom layout may combine any shared components." }),
      context.components.figure({ src: "presentation/assets/example.svg", alt: "Illustrative two-step diagram", caption: "Illustrative custom layout", metadata })),
    h("button", { type: "button", class: "reset editing-controls", onclick: () => {
      context.state.expanded = !context.state.expanded;
      context.rerender();
    } }, "Toggle details"),
    context.state.expanded && h("p", null, "Illustrative details. This state survives themes and printing."));
} });
})(window.Presentation);
