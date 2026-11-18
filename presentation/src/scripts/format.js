const isNum = (v) => typeof v === "number" && !Number.isNaN(v);
const fixed = (v, d = 3) => (isNum(v) ? v.toFixed(d) : "—");
const percent = (v, d = 1) => (isNum(v) ? `${(v * 100).toFixed(d)}%` : "—");
const compact = (v) =>
  new Intl.NumberFormat("en", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(v);
const count = (v) => new Intl.NumberFormat("en").format(v);
const signed = (v, d = 3) =>
  isNum(v) ? `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(d)}` : "—";
function monthLabel(value) {
  const [year, month] = String(value).slice(0, 7).split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, 1)).toLocaleString("en", {
    month: "short",
    year: "2-digit",
    timeZone: "UTC",
  });
}

// ---- Models, tiers, colours (lib/models.ts) ----
const TIERS = [
  { key: "t1_schedule", label: "Schedule" },
  { key: "t2_airport_today", label: "+ PIT today" },
  { key: "t3_inbound", label: "+ Inbound aircraft" },
  { key: "t4_weather", label: "+ Weather" },
];
const LEAKY = { key: "t4_LEAKY", label: "Leaky control" };
const FAMILY = {
  hgb: { label: "Boosted trees", color: "--series-1" },
  lr: { label: "Logistic regression", color: "--series-2" },
  baseline: { label: "Hour × carrier baseline", color: "--muted" },
};
const HEADLINE = "hgb__t4_weather";
const HEADLINE_LR = "lr__t4_weather";
const LEAKY_HGB = "hgb__t4_LEAKY";
function family(model) {
  if (model === "baseline") return "baseline";
  if (model.startsWith("hgb")) return "hgb";
  if (model.startsWith("lr")) return "lr";
  return "llm";
}
function tierLabel(model) {
  const key = model.split("__")[1];
  if (key === LEAKY.key) return LEAKY.label;
  return TIERS.find((t) => t.key === key)?.label ?? "";
}
function modelLabel(model) {
  const f = family(model);
  if (f === "baseline") return FAMILY.baseline.label;
  if (f === "llm") return model;
  return `${FAMILY[f].label}, ${tierLabel(model).replace(/^\+ /, "+")}`;
}
// ---- Round axis ticks: steps of 1, 2, 2.5 or 5 x 10^k (lib/scale.ts) ----
function niceAxis(values, n = 5, include = []) {
  const finite = [...values, ...include].filter(
    (v) => typeof v === "number" && Number.isFinite(v),
  );
  let lo = finite.length ? Math.min(...finite) : 0;
  let hi = finite.length ? Math.max(...finite) : 1;
  if (lo === hi) {
    lo -= 0.5;
    hi += 0.5;
  }
  const raw = (hi - lo) / Math.max(1, n - 1);
  const power = 10 ** Math.floor(Math.log10(raw));
  const step =
    [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ??
    10 * power;
  const start = Math.floor(lo / step + 1e-9) * step;
  const end = Math.ceil(hi / step - 1e-9) * step;
  const decimals = Math.max(
    0,
    -Math.floor(Math.log10(step) + 1e-9) + (step / power === 2.5 ? 1 : 0),
  );
  return {
    min: start,
    max: end,
    step,
    format: (v) => Number(v).toFixed(decimals),
  };
}
const unitAxis = {
  min: 0,
  max: 1,
  step: 0.2,
  format: (v) => Number(v).toFixed(1),
};

const TIME_SERIES = [
  {
    key: HEADLINE,
    name: `${FAMILY.hgb.label}, all tiers`,
    color: FAMILY.hgb.color,
  },
  {
    key: HEADLINE_LR,
    name: `${FAMILY.lr.label}, all tiers`,
    color: FAMILY.lr.color,
  },
  {
    key: "baseline",
    name: FAMILY.baseline.label,
    color: FAMILY.baseline.color,
  },
];

export {
  fixed,
  percent,
  count,
  signed,
  monthLabel,
  niceAxis,
  HEADLINE,
  HEADLINE_LR,
  modelLabel,
  TIME_SERIES,
};
