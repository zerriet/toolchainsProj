// Build the Astro presentation deck (Charlie's, ../presentation) for /presentation/ on the
// public site, with its interactive Explore and per-flight flights.json (team decision,
// 2026-11-17; no flight IDs). Set DECK_HOSTED_AGGREGATES=1 to hide the filters and drop it.
import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, rmSync } from "node:fs";

const aggregatesOnly = process.env.DECK_HOSTED_AGGREGATES === "1";
import { join } from "node:path";

const ui = new URL("..", import.meta.url).pathname;
const deck = join(ui, "..", "presentation");
const target = join(ui, "out", "presentation");
if (!existsSync(join(deck, "node_modules"))) {
  console.error("presentation/node_modules missing: run `npm ci` in presentation/ first");
  process.exit(1);
}
rmSync(target, { recursive: true, force: true });
execFileSync("npx", ["astro", "build", "--outDir", target], {
  cwd: deck, stdio: "inherit", env: { ...process.env, DECK_BASE: "/presentation", PUBLIC_DECK_HOSTED: aggregatesOnly ? "1" : "0" },
});
if (aggregatesOnly) {
  const assets = join(target, "_astro");
  for (const name of readdirSync(assets).filter((n) => /^flights-.*\.json$/.test(n))) rmSync(join(assets, name));
}
console.log(`presentation deck added at out/presentation/ (${aggregatesOnly ? "aggregates only" : "with interactive Explore"})`);
