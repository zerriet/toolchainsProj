// Ordinary scripts, ordered explicitly in ../index.html. No local fetch/import.
window.Presentation = {};
window.Presentation.config = {
  sections: [
    { id: "problem", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "approach", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "considerations", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "selection", presenter: "", minutes: 2, enabled: true, placement: "main" },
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
    // Closing slide shown during questions: QR code for the public dashboard.
    { id: "dashboard", presenter: "", minutes: 0, enabled: true, placement: "main" },
    { id: "over-time", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "example-custom", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
    { id: "example", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
  ],
  printAppendix: false,
  // Loaded as ordinary scripts, sequentially after the built-in sections.
  contributions: [
    { script: "presentation/contributions/example.js", style: "presentation/contributions/example.css" },
    { script: "presentation/contributions/xinran-results.js", style: "presentation/contributions/xinran-results.css" },
    { script: "presentation/contributions/dashboard-qr.js", style: "presentation/contributions/dashboard-qr.css" },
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
    { id: "dashboard", presenter: "", minutes: 0, enabled: true, placement: "main" },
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
