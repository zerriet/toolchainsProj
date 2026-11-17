const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const original = require('../../UI/lib/metrics.ts');
const scope = { window: { Presentation: {} } };
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../shared/metrics.js'), 'utf8'), scope);
const metrics = scope.window.Presentation.metrics;
const plain = value => JSON.parse(JSON.stringify(value));
test('presentation metrics agree exactly with unchanged dashboard metrics', () => {
  for (const [y, p] of [
    [[0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]],
    [[1, 1], [0, 1]],
    [[0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5]],
    [[], []],
  ]) {
    for (const name of ['rocAuc', 'averagePrecision', 'brier', 'logLoss', 'calibration']) {
      assert.deepEqual(plain(metrics[name](y, p)), plain(original[name](y, p)), name);
    }
    const curve = metrics.rocCurve(y, p).map(({ x, y }) => ({ fpr: x, tpr: y }));
    assert.deepEqual(plain(curve), plain(original.rocCurve(y, p)));
  }
});
const file = path.join(__dirname, '../../UI/public/data/flights_binary.json');
test('exported model metrics match the unchanged dashboard implementation exactly', { skip: !fs.existsSync(file) }, () => {
  const { y, p } = JSON.parse(fs.readFileSync(file));
  for (const [model, probabilities] of Object.entries(p)) {
    for (const name of ['rocAuc', 'averagePrecision', 'brier', 'logLoss']) {
      assert.equal(metrics[name](y, probabilities), original[name](y, probabilities), `${model}: ${name}`);
    }
  }
});
