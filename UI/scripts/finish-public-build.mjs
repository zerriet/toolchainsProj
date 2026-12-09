// After `next build` in public mode: replace out/data (copied from the local,
// per-flight export in public/data) with the aggregates-only public export,
// then refuse to continue if anything flight-level or local slipped through.
import { cpSync, existsSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const out = join(root, "out");
const source = join(root, "public-export");
const fail = (message) => {
  console.error(`public build check failed: ${message}`);
  process.exit(1);
};

if (!existsSync(join(source, "explore_slices.json"))) {
  fail("UI/public-export is missing; run scripts/10_export_dashboard.py --unified --allow-pending-llm --public --out UI/public-export");
}
rmSync(join(out, "data"), { recursive: true, force: true });
cpSync(source, join(out, "data"), { recursive: true });

const files = (dir) => readdirSync(dir).flatMap((name) => {
  const path = join(dir, name);
  return statSync(path).isDirectory() ? files(path) : [path];
});
const all = files(out);
const bytes = all.reduce((total, path) => total + statSync(path).size, 0);
for (const banned of ["flights_binary.json", "data.js"]) {
  if (all.some((path) => path.endsWith(`/data/${banned}`))) fail(`out/data/${banned} must not be published`);
}
// The deck's flights.json (no IDs) is published by team decision; it may only live in the deck.
if (all.some((path) => /flights-[^/]*\.json$/.test(path) && !path.includes("/presentation/_astro/"))) fail("per-flight data outside the presentation deck");
const home = root.split("/").slice(0, 3).join("/"); // e.g. /Users/name
for (const path of all.filter((p) => /\.(json|html|js|txt)$/.test(p))) {
  const text = readFileSync(path, "utf8");
  if (text.includes('"flight_id":')) fail(`${path} contains flight IDs`);
  if (text.includes(home + "/")) fail(`${path} contains a local path`);
}
const meta = JSON.parse(readFileSync(join(out, "data", "meta.json"), "utf8"));
if (!meta.public) fail("out/data/meta.json was not written by the public export");
if (bytes > 14e6) fail(`site is ${(bytes / 1e6).toFixed(1)} MB; expected under 14 MB`);
console.log(`public build ready: ${all.length} files, ${(bytes / 1e6).toFixed(2)} MB, dashboard data aggregates only; deck Explore includes its flights file (LLM ${meta.llm_status})`);
