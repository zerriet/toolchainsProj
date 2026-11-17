// Model names, tiers and colours. Colour follows the model family everywhere
// (never its rank), so filtering never repaints a series.

export const TIERS = [
  { key: "t1_schedule", label: "Schedule", short: "Schedule" },
  { key: "t2_airport_today", label: "+ PIT today", short: "+ PIT" },
  { key: "t3_inbound", label: "+ Inbound aircraft", short: "+ Inbound" },
  { key: "t4_weather", label: "+ Weather", short: "+ Weather" },
] as const;

export const LEAKY = { key: "t4_LEAKY", label: "Leaky control" } as const;

export const FAMILY = {
  hgb: { label: "Boosted trees", color: "var(--series-1)" },
  lr: { label: "Logistic regression", color: "var(--series-2)" },
  baseline: { label: "Hour × carrier baseline", color: "var(--muted)" },
  llm: { label: "LLM (Gemma)", color: "var(--series-3)" },
} as const;

export type Family = keyof typeof FAMILY;

export function family(model: string): Family {
  if (model === "baseline") return "baseline";
  if (model.startsWith("hgb")) return "hgb";
  if (model.startsWith("lr")) return "lr";
  return "llm";
}

export function tierLabel(model: string): string {
  const key = model.split("__")[1];
  if (key === LEAKY.key) return LEAKY.label;
  return TIERS.find((tier) => tier.key === key)?.label ?? "";
}

export function modelLabel(model: string): string {
  if (model === "mlp") return "MLP (3-seed ensemble)";
  const f = family(model);
  if (f === "baseline") return FAMILY.baseline.label;
  if (f === "llm") return model;
  return `${FAMILY[f].label}, ${tierLabel(model).replace(/^\+ /, "+")}`;
}

export const HEADLINE = "hgb__t4_weather";
export const HEADLINE_LR = "lr__t4_weather";
export const LEAKY_HGB = "hgb__t4_LEAKY";

// BTS reporting-carrier codes seen at PIT, for readers who do not know them.
export const CARRIERS: Record<string, string> = {
  AA: "American", AS: "Alaska", B6: "JetBlue", DL: "Delta", F9: "Frontier", G4: "Allegiant", MQ: "Envoy",
  NK: "Spirit", OH: "PSA", OO: "SkyWest", UA: "United", WN: "Southwest", YX: "Republic",
};

export const carrierLabel = (code: string) => (CARRIERS[code] ? `${CARRIERS[code]} (${code})` : code);
