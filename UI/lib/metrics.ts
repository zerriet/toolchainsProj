// Classification metrics computed in the browser on any slice of flights.
// They follow scikit-learn's definitions, so on the full test set they must
// match results/binary/summary.csv (checked in metrics.test.ts).

export type Labels = ArrayLike<number>; // 1 = departed >= 15 min late
export type Scores = ArrayLike<number>; // predicted probability of being late

function counts(y: Labels): { pos: number; neg: number } {
  let pos = 0;
  for (let i = 0; i < y.length; i++) pos += y[i] === 1 ? 1 : 0;
  return { pos, neg: y.length - pos };
}

/** Indices sorted by score, descending. */
function byScoreDesc(p: Scores): number[] {
  return Array.from({ length: p.length }, (_, i) => i).sort((a, b) => p[b] - p[a]);
}

/** ROC-AUC via average ranks (ties count half). Null when one class is absent. */
export function rocAuc(y: Labels, p: Scores): number | null {
  const { pos, neg } = counts(y);
  if (pos === 0 || neg === 0) return null;
  const order = Array.from({ length: p.length }, (_, i) => i).sort((a, b) => p[a] - p[b]);
  let rankSumPos = 0;
  for (let start = 0; start < order.length; ) {
    let end = start;
    while (end + 1 < order.length && p[order[end + 1]] === p[order[start]]) end++;
    const averageRank = (start + end) / 2 + 1;
    for (let k = start; k <= end; k++) if (y[order[k]] === 1) rankSumPos += averageRank;
    start = end + 1;
  }
  return (rankSumPos - (pos * (pos + 1)) / 2) / (pos * neg);
}

/** Average precision (scikit-learn's PR-AUC): sum over thresholds of (recall step) x precision. */
export function averagePrecision(y: Labels, p: Scores): number | null {
  const { pos } = counts(y);
  if (pos === 0) return null;
  const order = byScoreDesc(p);
  let tp = 0;
  let fp = 0;
  let previousRecall = 0;
  let ap = 0;
  for (let start = 0; start < order.length; ) {
    let end = start;
    while (end + 1 < order.length && p[order[end + 1]] === p[order[start]]) end++;
    for (let k = start; k <= end; k++) (y[order[k]] === 1 ? tp++ : fp++);
    const recall = tp / pos;
    ap += (recall - previousRecall) * (tp / (tp + fp));
    previousRecall = recall;
    start = end + 1;
  }
  return ap;
}

export function brier(y: Labels, p: Scores): number | null {
  if (y.length === 0) return null;
  let total = 0;
  for (let i = 0; i < y.length; i++) total += (p[i] - y[i]) ** 2;
  return total / y.length;
}

export function logLoss(y: Labels, p: Scores): number | null {
  if (y.length === 0) return null;
  // The project clips probabilities at 1e-12 before scoring (src/ml_model/metrics.py,
  // EPS). It matters: the baseline predicts exactly 0 for some flights.
  const eps = 1e-12;
  let total = 0;
  for (let i = 0; i < y.length; i++) {
    const q = Math.min(Math.max(p[i], eps), 1 - eps);
    total -= y[i] === 1 ? Math.log(q) : Math.log(1 - q);
  }
  return total / y.length;
}

export interface RocPoint {
  fpr: number;
  tpr: number;
}

/** ROC curve, thinned to at most maxPoints for drawing. */
export function rocCurve(y: Labels, p: Scores, maxPoints = 120): RocPoint[] {
  const { pos, neg } = counts(y);
  if (pos === 0 || neg === 0) return [];
  const order = byScoreDesc(p);
  const points: RocPoint[] = [{ fpr: 0, tpr: 0 }];
  let tp = 0;
  let fp = 0;
  for (let start = 0; start < order.length; ) {
    let end = start;
    while (end + 1 < order.length && p[order[end + 1]] === p[order[start]]) end++;
    for (let k = start; k <= end; k++) (y[order[k]] === 1 ? tp++ : fp++);
    points.push({ fpr: fp / neg, tpr: tp / pos });
    start = end + 1;
  }
  if (points.length <= maxPoints) return points;
  const step = (points.length - 1) / (maxPoints - 1);
  return Array.from({ length: maxPoints }, (_, i) => points[Math.round(i * step)]);
}

export interface CalibrationBin {
  predicted: number;
  observed: number;
  n: number;
}

/** Reliability curve with equal-count bins (scikit-learn's "quantile" strategy). */
export function calibration(y: Labels, p: Scores, bins = 10): CalibrationBin[] {
  if (y.length === 0) return [];
  const order = Array.from({ length: p.length }, (_, i) => i).sort((a, b) => p[a] - p[b]);
  const size = Math.max(1, Math.floor(order.length / bins));
  const result: CalibrationBin[] = [];
  for (let start = 0; start < order.length; start += size) {
    const slice = order.slice(start, start + size >= order.length - size / 2 ? order.length : start + size);
    let sp = 0;
    let sy = 0;
    for (const i of slice) {
      sp += p[i];
      sy += y[i];
    }
    result.push({ predicted: sp / slice.length, observed: sy / slice.length, n: slice.length });
    if (start + slice.length >= order.length) break;
  }
  return result;
}

export interface Metrics {
  n: number;
  posRate: number | null;
  rocAuc: number | null;
  prAuc: number | null;
  brier: number | null;
  logLoss: number | null;
}

export function allMetrics(y: Labels, p: Scores): Metrics {
  const { pos } = counts(y);
  return {
    n: y.length,
    posRate: y.length ? pos / y.length : null,
    rocAuc: rocAuc(y, p),
    prAuc: averagePrecision(y, p),
    brier: brier(y, p),
    logLoss: logLoss(y, p),
  };
}
