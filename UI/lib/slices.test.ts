// Run with: npm test
// The public Explore page reads slices pre-computed in Python
// (scripts/10_export_dashboard.py --public). They must match what this page
// computes in the browser from the full per-flight export.
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { allMetrics, calibration, rocCurve } from "./metrics.ts";

const full = new URL("../public/data/", import.meta.url);
const pub = new URL("../public-export/", import.meta.url);
const read = (dir: URL, name: string) => JSON.parse(readFileSync(new URL(name, dir), "utf8"));
const both = existsSync(new URL("flights_binary.json", full)) && existsSync(new URL("explore_slices.json", pub));
const sameCohort = both && read(full, "meta.json").cohort?.sha256 === read(pub, "meta.json").cohort?.sha256;

test("public slices match browser metrics on the same flights", { skip: !sameCohort && "needs full and public exports of one cohort" }, () => {
  const flights = read(full, "flights_binary.json");
  const { slices } = read(pub, "explore_slices.json");
  const checks: Array<[string, string, (i: number) => boolean]> = [
    ["all", "all", () => true],
    ["carrier", "WN", (i) => flights.carrier[i] === "WN"],
    ["weather", "bad", (i) => flights.bad_weather[i] === 1],
  ];
  for (const [dimension, value, keep] of checks) {
    const slice = slices.find((s: { dimension: string; value: string }) => s.dimension === dimension && s.value === value);
    const index = flights.y.map((_: number, i: number) => i).filter(keep);
    const y = index.map((i: number) => flights.y[i]);
    assert.equal(slice.n, index.length, `${dimension}=${value}: flight count`);
    for (const [model, expected] of Object.entries<Record<string, number>>(slice.metrics)) {
      const p = index.map((i: number) => flights.p[model][i]);
      const m = allMetrics(y, p);
      for (const [key, got] of [["roc_auc", m.rocAuc], ["pr_auc", m.prAuc], ["brier", m.brier], ["log_loss", m.logLoss]] as const) {
        assert.ok(Math.abs((got ?? NaN) - expected[key]) < 2e-6, `${dimension}=${value} ${model} ${key}: ${got} vs ${expected[key]}`);
      }
      if (slice.roc[model]) {
        const curve = rocCurve(y, p);
        assert.equal(curve.length, slice.roc[model].length, `${model} ROC points`);
        curve.forEach((pt, i) => {
          assert.ok(Math.abs(pt.fpr - slice.roc[model][i][0]) < 1e-4 && Math.abs(pt.tpr - slice.roc[model][i][1]) < 1e-4);
        });
      }
      if (slice.calibration[model]) {
        const bins = calibration(y, p);
        assert.deepEqual(bins.map((b) => b.n), slice.calibration[model].map((b: number[]) => b[2]));
        bins.forEach((b, i) => {
          assert.ok(Math.abs(b.predicted - slice.calibration[model][i][0]) < 1e-4 && Math.abs(b.observed - slice.calibration[model][i][1]) < 1e-4);
        });
      }
    }
  }
});
