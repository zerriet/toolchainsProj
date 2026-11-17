// Ordinary scripts, ordered explicitly in ../index.html. No local fetch/import.
window.Presentation = {};
window.Presentation.config = {
  sections: [
    { id: "problem", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "approach", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "considerations", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "selection", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "overview", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "tiers", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "over-time", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "explore", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "llm", presenter: "", minutes: 1, enabled: true, placement: "main" },
    { id: "example-custom", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
    { id: "example", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
  ],
  printAppendix: false,
  // Loaded as ordinary scripts, sequentially after the built-in sections.
  contributions: [
    { script: "presentation/contributions/example.js", style: "presentation/contributions/example.css" },
  ],
};

// Optional seven-minute main presentation. All other original sections remain appendix.
Presentation.presets = {
  sevenMinutes: [
    { id: "problem", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "approach", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "overview", presenter: "", minutes: 2, enabled: true, placement: "main" },
    { id: "llm", presenter: "", minutes: 1, enabled: true, placement: "main" },
    { id: "considerations", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "selection", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "tiers", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "over-time", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "explore", presenter: "", minutes: 2, enabled: true, placement: "appendix" },
    { id: "example", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
    { id: "example-custom", presenter: "", minutes: 0, enabled: false, placement: "appendix" },
  ],
};
// To use: Presentation.config.sections = Presentation.presets.sevenMinutes;
