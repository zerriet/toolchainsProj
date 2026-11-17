// Ordinary scripts, ordered explicitly in index.html. No local fetch/import.
window.Presentation = {};
window.Presentation.config = {
  sections: [
    { id: "problem", presenter: "", minutes: 2, enabled: true, placement: "main" },
    // Team approach: overview + one section per workstream (about 3 minutes).
    { id: "workstreams", presenter: "", minutes: 0.4, enabled: true, placement: "main" },
    { id: "infrastructure", presenter: "", minutes: 0.5, enabled: true, placement: "main" },
    { id: "data-preparation", presenter: "", minutes: 0.8, enabled: true, placement: "main" },
    { id: "baselines", presenter: "", minutes: 0.6, enabled: true, placement: "main" },
    { id: "machine-learning", presenter: "", minutes: 0.7, enabled: true, placement: "main" },
    // Results (3 min): replaced by the sections in contributions/xinran-results.js.
    { id: "overview", presenter: "", minutes: 2, enabled: false, placement: "main" },
    { id: "tiers", presenter: "", minutes: 2, enabled: false, placement: "main" },
    { id: "xr-models", presenter: "Xinran", minutes: 1, enabled: true, placement: "main" },
    { id: "xr-tiers", presenter: "Xinran", minutes: 0.75, enabled: true, placement: "main" },
    { id: "xr-classes", presenter: "Xinran", minutes: 0.5, enabled: true, placement: "main" },
    { id: "xr-llm", presenter: "Xinran", minutes: 0.75, enabled: true, placement: "main" },
    { id: "llm", presenter: "", minutes: 1, enabled: false, placement: "main" },
    // Live demo slot, right after the results.
    { id: "explore", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "over-time", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "example-custom", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
    { id: "example", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
  ],
  // Loaded as ordinary scripts, sequentially after the built-in sections.
  contributions: [
    { script: "contributions/workstreams.js?v=diagram", style: "contributions/workstreams.css?v=diagram" },
    { script: "contributions/example.js", style: "contributions/example.css" },
    { script: "contributions/xinran-results.js", style: "contributions/xinran-results.css" },
  ],
};

// Optional seven-minute main presentation. All other original sections remain appendix.
Presentation.presets = {
  sevenMinutes: [
    { id: "problem", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "approach", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "xr-models", presenter: "Xinran", minutes: 1, enabled: true, placement: "main" },
    { id: "xr-tiers", presenter: "Xinran", minutes: 0.75, enabled: true, placement: "main" },
    { id: "xr-classes", presenter: "Xinran", minutes: 0.5, enabled: true, placement: "main" },
    { id: "xr-llm", presenter: "Xinran", minutes: 0.75, enabled: true, placement: "main" },
    { id: "considerations", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "selection", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "explore", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "over-time", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "overview", presenter: "", minutes: 2, enabled: false, placement: "appendix" },
    { id: "tiers", presenter: "", minutes: 2, enabled: false, placement: "appendix" },
    { id: "llm", presenter: "", minutes: 1, enabled: false, placement: "appendix" },
    { id: "example", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
    { id: "example-custom", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
  ],
};
// To use: Presentation.config.sections = Presentation.presets.sevenMinutes;
