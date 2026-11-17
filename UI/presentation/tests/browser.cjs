/* Run: node UI/presentation/tests/browser.cjs [artifact-directory]
 * Requires Playwright + installed Chrome, and generated public/data/data.js.
 * The stable runtime fixture and actual team configuration are tested separately. */
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { execFileSync } = require('node:child_process');
const output = path.resolve(process.argv[2] || '/tmp/presentation-verification');
fs.mkdirSync(output, { recursive: true });
const url = pathToFileURL(path.resolve(__dirname, '../../index.html')).href;
const dataScope = { window: {} };
require('node:vm').runInNewContext(fs.readFileSync(path.resolve(__dirname, '../../public/data/data.js'), 'utf8'), dataScope);
const exported = dataScope.window.DASHBOARD_DATA;

// Configuration-independent runtime coverage: duplicate IDs, renderer isolation,
// local state, chart lifecycle, shared examples and both print modes.
execFileSync(process.execPath, [path.join(__dirname, 'runtime-browser.cjs'), path.join(output, 'runtime')], { stdio: 'inherit' });

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const errors = [];
  try {
    async function open(data = exported, offline = false) {
      const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
      page.on('pageerror', error => errors.push(error.message));
      page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
      // Inject only in the test browser. Disk exports are never rewritten.
      await page.addInitScript(data => {
        Object.defineProperty(window, 'DASHBOARD_DATA', { get: () => data, set: () => {} });
      }, data);
      if (offline) await page.route('https://cdnjs.cloudflare.com/**', route => route.abort());
      await page.goto(url);
      await page.waitForSelector('#xr-llm');
      return page;
    }
    const page = await open();
    const expected = ['problem', 'approach', 'considerations', 'selection', 'xr-models', 'xr-tiers', 'xr-classes', 'xr-llm', 'explore', 'over-time'];
    assert.deepEqual(await page.locator('section.slide').evaluateAll(nodes => nodes.map(n => n.id)), expected);
    assert.equal(await page.locator('#overview, #tiers, #llm').count(), 0);
    assert.equal(await page.locator('.section-error').count(), 0);
    assert.match(await page.locator('.speaking-time').innerText(), /13 min main · 2 min appendix/);
    const chartCount = await page.locator('canvas').count();

    // Live metrics only compare exported models. Historical MLP stays outside.
    const live = await page.locator('#xr-models .xr-current-models').innerText();
    assert.doesNotMatch(live, /0\.823|19 of 20|all 20/);
    assert.equal(await page.locator('#xr-models .xr-current-models table').last().locator('tbody tr').count(), 3);
    const liveData = await page.evaluate(() => Chart.getChart(document.querySelector('#xr-models canvas')).data.datasets[0].data);
    assert.deepEqual(liveData, ['baseline', 'lr__t4_weather', 'hgb__t4_weather'].map(id => exported.summary_binary.find(r => r.model === id).roc_auc));
    const history = await page.locator('#xr-models .xr-historical-models').innerText();
    assert.match(history, /70,055/);
    assert.match(history, /2025-01 to 2026-08/);
    assert.match(history, /Historical report values/);
    assert.match(history, /MLP, 3-seed ensemble/);
    assert.match(history, /0\.828/);
    const llmEvidence = await page.locator('#xr-llm .evidence').innerText();
    assert.match(llmEvidence, /2025-01 to 2026-08.*1,000 flights \(50 per month\)/);
    assert.doesNotMatch(llmEvidence, /same test months as the trained models/);
    assert.match(await page.locator('#xr-llm figcaption').innerText(), /0\.785; 95% CI 0\.751–0\.820/);
    assert.equal(await page.locator('#xr-llm figcaption').isVisible(), true);

    // Exercise actual hover interactions, not only the formatter in isolation.
    async function checkTooltips() {
      for (const id of ['xr-models', 'xr-llm']) {
        const canvas = page.locator(`#${id} canvas`);
        await canvas.scrollIntoViewIfNeeded();
        const bars = await canvas.evaluate(canvas => {
          const chart = Chart.getChart(canvas);
          return chart.getDatasetMeta(0).data.map((bar, i) => ({
            x: (bar.x + Math.max(bar.base, chart.chartArea.left)) / 2, y: bar.y,
            value: chart.data.datasets[0].data[i],
          }));
        });
        for (const bar of bars) {
          await canvas.hover({ position: { x: bar.x, y: bar.y } });
          const lines = await canvas.evaluate(canvas => Chart.getChart(canvas).tooltip.body.flatMap(body => body.lines));
          assert.ok(lines.some(line => line.startsWith(bar.value.toFixed(3))), `${id}: ${lines}`);
        }
      }
    }
    await checkTooltips();
    for (const id of ['xr-models', 'xr-tiers', 'xr-llm']) {
      const toggle = page.locator(`#${id} button.toggle`).first();
      await toggle.click();
      assert.equal(await toggle.innerText(), 'Show chart');
      await toggle.click();
    }
    await page.locator('#explore select').nth(2).selectOption({ index: 1 });
    const slice = await page.locator('#explore .slice-note').innerText();
    const values = await page.locator('#explore .tile .value').allTextContents();
    for (let i = 0; i < 4; i++) await page.evaluate(() => Presentation.renderAll());
    assert.equal(await page.evaluate(() => Object.keys(Chart.instances).length), chartCount);
    await page.getByRole('button', { name: 'Theme', exact: true }).click();
    await page.emulateMedia({ colorScheme: 'dark' });
    await page.waitForTimeout(100);
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
    await checkTooltips();
    await page.screenshot({ path: path.join(output, 'screen.png'), fullPage: true });

    await page.emulateMedia({ media: 'print' });
    assert.equal(await page.locator('#over-time').isVisible(), false);
    assert.equal(await page.locator('.editing-controls').isVisible(), false);
    await page.pdf({ path: path.join(output, 'main.pdf'), preferCSSPageSize: true, printBackground: true });
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
    assert.equal(await page.locator('#explore .slice-note').innerText(), slice);
    assert.deepEqual(await page.locator('#explore .tile .value').allTextContents(), values);
    await page.evaluate(() => { Presentation.config.printAppendix = true; Presentation.renderAll(); });
    assert.equal(await page.locator('#over-time').isVisible(), true);
    await page.pdf({ path: path.join(output, 'with-appendix.pdf'), preferCSSPageSize: true, printBackground: true });
    // Check the physical PDFs too: no hidden-table interaction is needed for CIs.
    for (const name of ['main', 'with-appendix']) {
      const text = execFileSync('pdftotext', ['-raw', path.join(output, `${name}.pdf`), '-'], { encoding: 'utf8' });
      const compactText = text.replace(/\s+/g, '');
      assert.ok(/95%CI0\.751[–-]0\.820/.test(compactText), `${name}: missing printed LLM interval`);
      assert.ok(compactText.includes('Historicalreportvalues'), `${name}: missing historical-study label`);
      assert.ok(compactText.includes('70,055'), `${name}: missing historical sample size`);
      assert.equal(compactText.includes('Monthbymonth'), name === 'with-appendix');
    }
    await page.emulateMedia({ media: 'screen' });
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.waitForTimeout(200);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `horizontal overflow at ${width}`);
    }
    await page.evaluate(() => {
      Presentation.config.sections = Presentation.presets.sevenMinutes;
      Presentation.config.printAppendix = false;
      Presentation.renderAll();
    });
    assert.match(await page.locator('.speaking-time').innerText(), /7 min main/);
    await page.emulateMedia({ media: 'print' });
    assert.equal(await page.locator('#explore').isVisible(), false);
    assert.equal(await page.locator('#xr-llm').isVisible(), true);
    await page.pdf({ path: path.join(output, 'seven-minute-main.pdf'), preferCSSPageSize: true, printBackground: true });

    // Cohort/count matching never silently merges historical MLP into the export.
    // Also verify the title follows the displayed values when a different model wins.
    for (const months of [12, 20]) {
      const data = structuredClone(exported);
      data.meta.test_months = ['2025-01', months === 20 ? '2026-08' : '2025-12'];
      data.meta.n_months = months;
      data.meta.n_flights = months === 20 ? 70055 : 42547;
      data.summary_binary.find(r => r.model === 'lr__t4_weather').roc_auc = 0.95;
      const variant = await open(data);
      assert.match(await variant.locator('#xr-models h2').innerText(), /Logistic regression/);
      assert.equal(await variant.locator('#xr-models .xr-historical-models').innerText(), history);
      assert.equal(await variant.locator('#xr-llm .evidence').innerText(), llmEvidence);
      assert.equal(await variant.locator('#xr-models .xr-current-models table').last().locator('tbody tr').count(), 3);
      await variant.close();
    }
    // Multiclass absence and presence: synthetic values exercise UI only.
    for (const present of [false, true]) {
      const data = structuredClone(exported);
      data.summary_multiclass = present ? data.summary_binary.map(r => ({ ...r,
        'roc_auc_60+': .8, 'roc_auc_15-59': .75, 'pr_auc_60+': .4,
        'share_under 15': .82, 'share_15-59': .11, 'share_60+': .07, roc_auc_late15: .82,
      })) : null;
      const variant = await open(data);
      assert.equal(await variant.locator('#xr-classes canvas').count(), present ? 1 : 0);
      assert.equal(await variant.locator('.section-error').count(), 0);
      if (!present) assert.match(await variant.locator('#xr-classes').innerText(), /not exported/);
      else assert.match(await variant.locator('#xr-classes').innerText(), /correlation is not measured on the current export/);
      await variant.close();
    }
    const offline = await open(exported, true);
    assert.equal(await offline.locator('section.slide').count(), expected.length);
    assert.equal(await offline.locator('canvas').count(), 0);
    assert.ok(await offline.locator('table:visible').count() >= 10);
    assert.match(await offline.locator('#xr-models').innerText(), /Chart library unavailable/);
    // A failed CDN request is expected in this last case; uncaught JS errors aren't.
    assert.deepEqual(errors.filter(e => !e.includes('net::ERR_FAILED')), []);
    fs.writeFileSync(path.join(output, 'verification.json'), JSON.stringify({ status: 'passed', sections: expected, chartCount, slice, pageErrors: [] }, null, 2));
    console.log(`Team presentation checks passed; artifacts: ${output}`);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
