// ---- Metrics, same definitions as scikit-learn (lib/metrics.ts) ----
function counts(y) {
  let pos = 0;
  for (let i = 0; i < y.length; i++) pos += y[i] === 1 ? 1 : 0;
  return { pos, neg: y.length - pos };
}
const byScoreDesc = (p) =>
  Array.from({ length: p.length }, (_, i) => i).sort((a, b) => p[b] - p[a]);
function rocAuc(y, p) {
  const { pos, neg } = counts(y);
  if (pos === 0 || neg === 0) return null;
  const order = Array.from({ length: p.length }, (_, i) => i).sort(
    (a, b) => p[a] - p[b],
  );
  let rankSumPos = 0;
  for (let start = 0; start < order.length;) {
    let end = start;
    while (end + 1 < order.length && p[order[end + 1]] === p[order[start]])
      end++;
    const averageRank = (start + end) / 2 + 1;
    for (let k = start; k <= end; k++)
      if (y[order[k]] === 1) rankSumPos += averageRank;
    start = end + 1;
  }
  return (rankSumPos - (pos * (pos + 1)) / 2) / (pos * neg);
}
function averagePrecision(y, p) {
  const { pos } = counts(y);
  if (pos === 0) return null;
  const order = byScoreDesc(p);
  let tp = 0,
    fp = 0,
    previousRecall = 0,
    ap = 0;
  for (let start = 0; start < order.length;) {
    let end = start;
    while (end + 1 < order.length && p[order[end + 1]] === p[order[start]])
      end++;
    for (let k = start; k <= end; k++) y[order[k]] === 1 ? tp++ : fp++;
    const recall = tp / pos;
    ap += (recall - previousRecall) * (tp / (tp + fp));
    previousRecall = recall;
    start = end + 1;
  }
  return ap;
}
function brier(y, p) {
  if (y.length === 0) return null;
  let total = 0;
  for (let i = 0; i < y.length; i++) total += (p[i] - y[i]) ** 2;
  return total / y.length;
}
function logLoss(y, p) {
  if (y.length === 0) return null;
  // The project clips probabilities at 1e-12 (src/ml_model/metrics.py); the baseline predicts exact zeros.
  const eps = 1e-12;
  let total = 0;
  for (let i = 0; i < y.length; i++) {
    const q = Math.min(Math.max(p[i], eps), 1 - eps);
    total -= y[i] === 1 ? Math.log(q) : Math.log(1 - q);
  }
  return total / y.length;
}
function rocCurve(y, p, maxPoints = 120) {
  const { pos, neg } = counts(y);
  if (pos === 0 || neg === 0) return [];
  const order = byScoreDesc(p);
  const points = [{ x: 0, y: 0 }];
  let tp = 0,
    fp = 0;
  for (let start = 0; start < order.length;) {
    let end = start;
    while (end + 1 < order.length && p[order[end + 1]] === p[order[start]])
      end++;
    for (let k = start; k <= end; k++) y[order[k]] === 1 ? tp++ : fp++;
    points.push({ x: fp / neg, y: tp / pos });
    start = end + 1;
  }
  if (points.length <= maxPoints) return points;
  const step = (points.length - 1) / (maxPoints - 1);
  return Array.from(
    { length: maxPoints },
    (_, i) => points[Math.round(i * step)],
  );
}
function calibration(y, p, bins = 10) {
  if (y.length === 0) return [];
  const order = Array.from({ length: p.length }, (_, i) => i).sort(
    (a, b) => p[a] - p[b],
  );
  const size = Math.max(1, Math.floor(order.length / bins));
  const result = [];
  for (let start = 0; start < order.length; start += size) {
    const slice = order.slice(
      start,
      start + size >= order.length - size / 2 ? order.length : start + size,
    );
    let sp = 0,
      sy = 0;
    for (const i of slice) {
      sp += p[i];
      sy += y[i];
    }
    result.push({
      predicted: sp / slice.length,
      observed: sy / slice.length,
      n: slice.length,
    });
    if (start + slice.length >= order.length) break;
  }
  return result;
}
function allMetrics(y, p) {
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

export {
  counts,
  rocAuc,
  averagePrecision,
  brier,
  logLoss,
  rocCurve,
  calibration,
  allMetrics,
};
