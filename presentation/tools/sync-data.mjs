// Copy the Explore columns from the local dashboard export into src/chart-data/flights.json.
// Run after scripts/10_export_dashboard.py; the result is gitignored (per-flight data).
import { readFileSync, writeFileSync } from "node:fs";

const source = new URL("../../UI/public/data/flights_binary.json", import.meta.url);
const target = new URL("../src/chart-data/flights.json", import.meta.url);
const F = JSON.parse(readFileSync(source, "utf8"));
const round = (v) => Math.round(v * 1e4) / 1e4; // display only; headline numbers are fixed in the slides
const p = Object.fromEntries(Object.entries(F.p).map(([model, values]) => [model, values.map(round)]));
const out = { date: F.date, hour: F.hour, carrier: F.carrier, inbound: F.inbound, first_flight: F.first_flight, bad_weather: F.bad_weather, y: F.y, p };
writeFileSync(target, JSON.stringify(out));
console.log(`wrote ${target.pathname}: ${F.y.length} flights, models: ${Object.keys(p).join(", ")}`);
