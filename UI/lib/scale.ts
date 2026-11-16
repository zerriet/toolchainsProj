// Round axis ticks. Recharts' automatic ticks can land on steps like 0.075,
// which two-decimal labels then misstate (0.68, 0.75, 0.82). This picks a step
// of 1, 2, 2.5 or 5 x 10^k and exactly the decimals that step needs.

export interface Axis {
  domain: [number, number];
  ticks: number[];
  format: (value: number) => string;
}

export function niceAxis(values: Array<number | null | undefined>, count = 5, include: number[] = []): Axis {
  const finite = [...values, ...include].filter((v): v is number => typeof v === "number" && Number.isFinite(v));
  let lo = finite.length ? Math.min(...finite) : 0;
  let hi = finite.length ? Math.max(...finite) : 1;
  if (lo === hi) {
    lo -= 0.5;
    hi += 0.5;
  }
  const raw = (hi - lo) / Math.max(1, count - 1);
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? 10 * power;
  const start = Math.floor(lo / step + 1e-9) * step;
  const end = Math.ceil(hi / step - 1e-9) * step;
  const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9) + (step / power === 2.5 ? 1 : 0));
  const ticks: number[] = [];
  for (let t = start; t <= end + step / 2; t += step) ticks.push(Number(t.toFixed(decimals + 2)));
  return { domain: [ticks[0], ticks[ticks.length - 1]], ticks, format: (v) => Number(v).toFixed(decimals) };
}

/** Fixed 0..1 axis in steps of 0.2 (ROC curves, AUC from chance to perfect). */
export const unitAxis: Axis = {
  domain: [0, 1],
  ticks: [0, 0.2, 0.4, 0.6, 0.8, 1],
  format: (v) => Number(v).toFixed(1),
};
