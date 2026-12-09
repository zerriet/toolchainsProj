// Run with: npm test   (Node's built-in test runner, no extra dependencies)
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { averagePrecision, brier, calibration, logLoss, rocAuc, rocCurve } from "./metrics.ts";

test("hand-checked small cases", () => {
  const y = [0, 0, 1, 1];
  const p = [0.1, 0.4, 0.35, 0.8];
  assert.equal(rocAuc(y, p), 0.75);
  assert.ok(Math.abs((averagePrecision(y, p) ?? 0) - 0.8333333333) < 1e-9);
  assert.ok(Math.abs((brier(y, p) ?? 0) - 0.158125) < 1e-12);
  assert.equal(rocAuc([1, 1], [0.2, 0.9]), null); // one class only: undefined, not 0.5
  assert.equal(rocAuc([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5]), 0.5); // all tied
});

test("ROC curve and calibration bins are well formed", () => {
  const y = Array.from({ length: 1000 }, (_, i) => (i % 5 === 0 ? 1 : 0));
  const p = y.map((v, i) => (v ? 0.6 : 0.3) + ((i * 7919) % 100) / 1000);
  const curve = rocCurve(y, p, 50);
  assert.ok(curve.length <= 50);
  assert.deepEqual(curve[0], { fpr: 0, tpr: 0 });
  assert.deepEqual(curve[curve.length - 1], { fpr: 1, tpr: 1 });
  const bins = calibration(y, p, 10);
  assert.equal(bins.reduce((total, bin) => total + bin.n, 0), 1000);
});

// The dashboard's numbers must agree with the Python evaluation. Exported
// probabilities are rounded to 4 decimals; measured on the 2025 test set that
// moves ROC-AUC / PR-AUC by at most 4.1e-4 (ties created in the top tail), so
// the tolerance is 5e-4 - invisible at the 3 decimals the dashboard displays.
const dataDir = new URL("../public/data/", import.meta.url);
const exported = existsSync(new URL("flights_binary.json", dataDir));

test("matches results/binary/summary.csv on the full test set", { skip: !exported && "run scripts/10_export_dashboard.py first" }, () => {
  const flights = JSON.parse(readFileSync(new URL("flights_binary.json", dataDir), "utf8"));
  const summary: Array<Record<string, number | string>> = JSON.parse(
    readFileSync(new URL("summary_binary.json", dataDir), "utf8"),
  );
  for (const row of summary) {
    const p = flights.p[row.model as string];
    assert.ok(p, `probabilities exported for ${row.model}`);
    const checks: Array<[string, number | null, number, number]> = [
      ["roc_auc", rocAuc(flights.y, p), row.roc_auc as number, 5e-4],
      ["pr_auc", averagePrecision(flights.y, p), row.pr_auc as number, 5e-4],
      ["brier", brier(flights.y, p), row.brier as number, 1e-5],
      ["log_loss", logLoss(flights.y, p), row.log_loss as number, 2e-4],
    ];
    for (const [name, got, want, tolerance] of checks) {
      assert.ok(got !== null && Math.abs(got - want) <= tolerance,
        `${row.model} ${name}: dashboard ${got} vs Python ${want}`);
    }
  }
});
