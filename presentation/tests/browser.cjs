/* Run: node presentation/tests/browser.cjs [artifact-directory]
 * Requires Playwright + installed Chrome in your test environment; no app dependency. */
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const output = path.resolve(process.argv[2] || '/tmp/presentation-verification');
fs.mkdirSync(output, { recursive: true });
const url = pathToFileURL(path.resolve(__dirname, '../index.html')).href;
(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(url);
    await page.waitForSelector("#explore");
    assert.equal(await page.getByRole('complementary', { name: 'Presentation controls' }).count(), 0);
    assert.deepEqual(await page.locator('section.slide').evaluateAll(nodes => nodes.map(n => n.id)),
      ['problem', 'workstreams', 'infrastructure', 'data-preparation', 'baselines', 'machine-learning',
       'xr-models', 'xr-tiers', 'xr-classes', 'xr-llm', 'explore', 'over-time']);
    assert.equal(await page.locator('.section-error').count(), 0);
    // Use the original sections as a stable fixture for interaction checks.
    await page.evaluate(() => {
      const originals = ['problem', 'approach', 'considerations', 'selection', 'overview', 'tiers', 'over-time', 'explore', 'llm'];
      Presentation.config.sections = originals.map(id => ({ id, minutes: 1, enabled: true, placement: 'main' }));
      Presentation.renderAll();
    });
    const ids = () => page.locator('section.slide').evaluateAll(nodes => nodes.map(n => n.id));
    assert.deepEqual(await ids(), ['problem', 'approach', 'considerations', 'selection', 'overview', 'tiers', 'over-time', 'explore', 'llm']);
    await page.waitForFunction(() => typeof Chart !== 'undefined');
    assert.equal(await page.locator('canvas').count(), 11);
    assert.equal(await page.evaluate(() => Object.keys(Chart.instances).length), 11);
    assert.equal(await page.evaluate(() => Object.isFrozen(Presentation.data.flights_binary.p.baseline)), true);
    // The original chart/table interaction.
    const toggle = page.locator('#tiers button.toggle').first();
    await toggle.click();
    assert.equal(await toggle.innerText(), 'Show chart');
    assert.equal(await page.locator('#tiers .table-wrap').first().isVisible(), true);
    await toggle.click();
    await page.locator('#tiers select').selectOption('brier');
    await page.locator('#over-time select').selectOption('log_loss');
    await page.locator('#selection select').selectOption('50');
    await page.locator('#explore select').nth(2).selectOption({ index: 1 });
    const slice = await page.locator('#explore .slice-note').innerText();
    const exploreMetrics = await page.locator('#explore .tile .value').allTextContents();
    assert.match(slice, /carrier/);
    for (let i = 0; i < 4; i++) await page.evaluate(() => Presentation.renderAll());
    assert.equal(await page.evaluate(() => Object.keys(Chart.instances).length), 11);
    await page.emulateMedia({ colorScheme: 'dark' });
    assert.equal(await page.locator('html').evaluate(el => getComputedStyle(el).colorScheme), 'light');
    await page.waitForTimeout(100);
    assert.equal(await page.locator('#explore .slice-note').innerText(), slice);
    assert.deepEqual(await page.locator('#explore .tile .value').allTextContents(), exploreMetrics);
    await page.screenshot({ path: path.join(output, 'screen.png'), fullPage: true });
    // Both contribution styles are disabled by default, then render when enabled.
    assert.equal(await page.locator('#example').count(), 0);
    await page.evaluate(() => {
      Presentation.config.sections.filter(e => e.id.startsWith('example')).forEach(e => e.enabled = true);
      Presentation.renderAll();
    });
    assert.match(await page.locator('#example').innerText(), /illustrative/i);
    assert.equal(await page.locator('#example img').evaluate(img => img.complete && img.naturalWidth > 0), true);
    assert.equal(await page.locator('#example table').count(), 2);
    assert.equal(await page.evaluate(() => Object.keys(Chart.instances).length), 12);
    await page.locator('#example-custom button').click();
    assert.match(await page.locator('#example-custom').innerText(), /Illustrative details/);
    assert.match(await page.evaluate(() => Presentation.components.evidence().textContent), /Source: Unspecified.*Sample size: Unspecified/);
    await page.evaluate(() => {
      Presentation.config.sections.filter(e => e.id.startsWith('example')).forEach(e => e.enabled = false);
      Presentation.renderAll();
    });
    assert.equal(await page.evaluate(() => Object.keys(Chart.instances).length), 11);
    // Contract: config controls order/enabling, renderer failure remains local,
    // pending charts and onCleanup from a failed renderer are discarded.
    const contract = await page.evaluate(() => {
      const P = Presentation;
      let duplicate;
      try { P.registerSection({ id: 'problem', render() {} }); } catch (e) { duplicate = e.message; }
      window.disposed = 0;
      P.registerSection({ id: 'broken-example', render(ctx) {
        ctx.onCleanup(() => window.disposed++);
        ctx.charts.register(document.createElement('canvas'), () => { throw Error('should never run'); });
        throw Error('Deliberate failure for verification');
      } });
      P.registerSection({ id: 'model-results', render(ctx) {
        ctx.state.renders = (ctx.state.renders || 0) + 1;
        return ctx.shared.slide(ctx.id, 'Contract check', 'Appendix sentinel', null,
          ctx.shared.h('p', null, 'APPENDIX_SENTINEL', ` Render ${ctx.state.renders}`));
      } });
      P.config.sections.find(e => e.id === 'overview').enabled = false;
      P.config.sections.unshift({ id: 'broken-example', minutes: 0, placement: 'main', enabled: true });
      P.config.sections.unshift({ id: 'model-results', presenter: 'Teammate', minutes: 1, placement: 'appendix', enabled: true });
      P.renderAll();
      let duplicateConfig;
      P.config.sections.push({ ...P.config.sections[0] });
      try { P.orderedSections(); } catch (e) { duplicateConfig = e.message; }
      P.config.sections.pop();
      return { duplicate, duplicateConfig, disposed: window.disposed, order: P.orderedSections().map(e => e.id) };
    });
    assert.match(contract.duplicate, /Duplicate presentation section ID: problem/);
    assert.match(contract.duplicateConfig, /Duplicate configured section ID/);
    assert.equal(contract.disposed, 1);
    assert.equal(contract.order.at(-1), 'model-results');
    assert.equal(await page.locator('#overview').count(), 0);
    assert.match(await page.locator('#broken-example').innerText(), /Deliberate failure/);
    assert.equal(await page.locator('#llm').count(), 1);
    assert.match(await page.locator('#model-results .section-meta').innerText(), /Teammate/);
    await page.evaluate(() => {
      Presentation.config.sections.find(e => e.id === 'broken-example').enabled = false;
      Presentation.config.sections.find(e => e.id === 'overview').enabled = true;
      Presentation.renderAll();
    });
    await page.emulateMedia({ media: 'print' });
    assert.equal(await page.locator('#model-results').isVisible(), true);
    assert.equal(await page.locator('#explore .slice-note').innerText(), slice);
    assert.deepEqual(await page.locator('#explore .tile .value').allTextContents(), exploreMetrics);
    await page.pdf({ path: path.join(output, 'with-appendix.pdf'), preferCSSPageSize: true, printBackground: true });
    // Screen overflow at desktop and mobile widths.
    await page.emulateMedia({ media: 'screen' });
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.waitForTimeout(100);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `horizontal overflow at ${width}`);
    }
    // The shorter preset keeps results in main and supporting sections in appendix.
    await page.evaluate(() => {
      Presentation.config.sections = Presentation.presets.sevenMinutes;
      Presentation.renderAll();
    });
    assert.deepEqual(await ids(), ['problem', 'approach', 'xr-models', 'xr-tiers', 'xr-classes', 'xr-llm', 'considerations', 'selection', 'explore', 'over-time']);
    await page.emulateMedia({ media: 'print' });
    assert.equal(await page.locator('#over-time').isVisible(), true);
    await page.pdf({ path: path.join(output, 'seven-minute-main.pdf'), preferCSSPageSize: true, printBackground: true });
    // Offline Chart.js: all narrative and tables remain usable from file://.
    const offline = await browser.newPage();
    await offline.route('https://cdnjs.cloudflare.com/**', route => route.abort());
    await offline.goto(url);
    assert.equal(await offline.locator('section.slide').count(), 12);
    assert.equal(await offline.locator('canvas').count(), 0);
    assert.ok(await offline.locator('table:visible').count() > 10);
    assert.match(await offline.locator('#over-time').innerText(), /Chart library unavailable/);
    assert.deepEqual(errors, []);
    fs.writeFileSync(path.join(output, 'verification.json'), JSON.stringify({ status: 'passed', charts: 11, slice, exploreMetrics, contract, pageErrors: errors }, null, 2));
    console.log(`Browser checks passed; screenshots and PDFs: ${output}`);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
