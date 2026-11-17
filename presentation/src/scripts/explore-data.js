import { allMetrics, calibration, rocCurve } from "./metrics.js";
import { HEADLINE, HEADLINE_LR, TIME_SERIES, niceAxis } from "./format.js";

function inBand(hour, band) {
  if (band === "early") return hour < 9;
  if (band === "late_morning") return hour >= 9 && hour < 12;
  if (band === "afternoon") return hour >= 12 && hour < 17;
  if (band === "evening") return hour >= 17;
  return true;
}
export function calculate(F, f) {
  const index = [];
  for (let i = 0; i < F.y.length; i++) {
    const month = F.date[i].slice(0, 7);
    if (month < f.from || month > f.to) continue;
    if (f.carrier !== "all" && F.carrier[i] !== f.carrier) continue;
    if (!inBand(F.hour[i], f.band)) continue;
    if (f.inbound !== "all" && F.inbound[i] !== f.inbound) continue;
    if (
      f.weather !== "all" &&
      F.bad_weather[i] !== (f.weather === "bad" ? 1 : 0)
    )
      continue;
    if (f.first !== "all" && F.first_flight[i] !== (f.first === "yes" ? 1 : 0))
      continue;
    index.push(i);
  }
  const y = index.map((i) => F.y[i]);
  const metrics = {},
    probs = {};
  for (const [model, p] of Object.entries(F.p)) {
    probs[model] = index.map((i) => p[i]);
    metrics[model] = allMetrics(y, probs[model]);
  }
  const positives = y.reduce((a, b) => a + b, 0);
  const tooFew = index.length < 200 || positives < 10;
  let curves = null;
  if (!tooFew) {
    const cal = TIME_SERIES.filter((s) => s.key !== HEADLINE_LR).map((s) => ({
      ...s,
      points: calibration(y, probs[s.key]),
    }));
    curves = {
      roc: TIME_SERIES.map((s) => ({
        ...s,
        points: rocCurve(y, probs[s.key]),
      })),
      cal,
      calAxis: niceAxis(
        cal.flatMap((s) => s.points.flatMap((p) => [p.predicted, p.observed])),
        5,
        [0],
      ),
    };
    // Functions cannot cross the worker boundary.
    delete curves.calAxis.format;
  }
  return {
    n: index.length,
    total: F.y.length,
    positives,
    tooFew,
    metrics,
    curves,
    best: metrics[HEADLINE],
    base: metrics.baseline,
  };
}
