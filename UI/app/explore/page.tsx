"use client";

import { useMemo, useState } from "react";
import { Notice, PageHeader, Select, Status } from "@/components/Basics";
import { MIN_FLIGHTS, SliceResults, buildCurves } from "@/components/SliceResults";
import { type ExploreSlice, type ExploreSlices, type Flights, PUBLIC_SITE, useData } from "@/lib/data";
import { count, monthLabel } from "@/lib/format";
import { type Metrics, allMetrics, calibration, rocCurve } from "@/lib/metrics";
import { carrierLabel } from "@/lib/models";

const HOUR_BANDS = [
  { value: "all", label: "All day" },
  { value: "early", label: "Before 09:00" },
  { value: "late_morning", label: "09:00–11:59" },
  { value: "afternoon", label: "12:00–16:59" },
  { value: "evening", label: "17:00 and later" },
] as const;
const INBOUND = [
  { value: "all", label: "Any" },
  { value: "arrived", label: "Arrived" },
  { value: "airborne", label: "Airborne (left its origin)" },
  { value: "overdue", label: "Overdue" },
  { value: "not_due", label: "Not due yet" },
  { value: "none", label: "No inbound aircraft" },
];
const WEATHER = [{ value: "all", label: "Any" }, { value: "bad", label: "Rain, snow, storm or fog" }, { value: "clear", label: "None of those" }];
const FIRST_FLIGHT = [{ value: "all", label: "Any" }, { value: "yes", label: "Yes" }, { value: "no", label: "No" }];

function inBand(hour: number, band: string): boolean {
  if (band === "early") return hour < 9;
  if (band === "late_morning") return hour >= 9 && hour < 12;
  if (band === "afternoon") return hour >= 12 && hour < 17;
  if (band === "evening") return hour >= 17;
  return true;
}

export default function Explore() {
  return PUBLIC_SITE ? <PublicExplore /> : <LocalExplore />;
}

// Local: every filter combination, recomputed in the browser from each flight.
function LocalExplore() {
  const flights = useData<Flights>("flights_binary.json");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [carrier, setCarrier] = useState("all");
  const [band, setBand] = useState("all");
  const [inbound, setInbound] = useState("all");
  const [weather, setWeather] = useState("all");
  const [firstFlight, setFirstFlight] = useState("all");

  const months = useMemo(() => (flights.data ? flights.data.date.map((d) => d.slice(0, 7)) : []), [flights.data]);
  const monthOptions = useMemo(() => [...new Set(months)].sort().map((m) => ({ value: m, label: monthLabel(m) })), [months]);
  const carrierOptions = useMemo(() => {
    if (!flights.data) return [];
    const tally = new Map<string, number>();
    for (const c of flights.data.carrier) tally.set(c, (tally.get(c) ?? 0) + 1);
    return [...tally.entries()].sort((a, b) => b[1] - a[1]).map(([c, n]) => ({ value: c, label: `${carrierLabel(c)}, ${count(n)}` }));
  }, [flights.data]);

  const slice = useMemo(() => {
    const f = flights.data;
    if (!f) return null;
    const start = from || monthOptions[0]?.value;
    const end = to || monthOptions[monthOptions.length - 1]?.value;
    const index: number[] = [];
    for (let i = 0; i < f.y.length; i++) {
      if (months[i] < start || months[i] > end) continue;
      if (carrier !== "all" && f.carrier[i] !== carrier) continue;
      if (!inBand(f.hour[i], band)) continue;
      if (inbound !== "all" && f.inbound[i] !== inbound) continue;
      if (weather !== "all" && f.bad_weather[i] !== (weather === "bad" ? 1 : 0)) continue;
      if (firstFlight !== "all" && f.first_flight[i] !== (firstFlight === "yes" ? 1 : 0)) continue;
      index.push(i);
    }
    const y = index.map((i) => f.y[i]);
    const metrics: Record<string, Metrics> = {};
    const probs: Record<string, number[]> = {};
    for (const [model, p] of Object.entries(f.p)) {
      probs[model] = index.map((i) => p[i]);
      metrics[model] = allMetrics(y, probs[model]);
    }
    const curves = index.length < MIN_FLIGHTS ? null
      : buildCurves((key) => rocCurve(y, probs[key]), (key) => calibration(y, probs[key]));
    return { n: index.length, late: y.reduce((a, b) => a + b, 0), metrics, curves };
  }, [flights.data, months, monthOptions, from, to, carrier, band, inbound, weather, firstFlight]);

  if (!flights.data || !slice) return <Status error={flights.error} what="per-flight results" />;
  const total = flights.data.y.length;
  const reset = () => {
    setFrom(""); setTo(""); setCarrier("all"); setBand("all"); setInbound("all"); setWeather("all"); setFirstFlight("all");
  };

  return (
    <>
      <PageHeader title="Explore the test flights">
        Choose a slice of the {count(total)} test flights. Every number and chart below is recomputed for that
        slice in your browser, with the same definitions as the Python evaluation.
      </PageHeader>

      <div className="flex flex-wrap items-end gap-3">
        <Select label="From" value={from || monthOptions[0]?.value} options={monthOptions} onChange={setFrom} />
        <Select label="To" value={to || monthOptions[monthOptions.length - 1]?.value} options={monthOptions} onChange={setTo} />
        <Select label="Carrier" value={carrier} options={[{ value: "all", label: "All carriers" }, ...carrierOptions]} onChange={setCarrier} />
        <Select label="Scheduled departure" value={band} options={[...HOUR_BANDS]} onChange={setBand} />
        <Select label="Inbound aircraft at the cutoff" value={inbound} options={INBOUND} onChange={setInbound} />
        <Select label="Weather at the cutoff" value={weather} options={WEATHER} onChange={setWeather} />
        <Select label="First flight of the day" value={firstFlight} options={FIRST_FLIGHT} onChange={setFirstFlight} />
        <button
          type="button"
          onClick={reset}
          className="rounded-md px-3 py-1.5 text-sm"
          style={{ border: "1px solid var(--border)", color: "var(--text-secondary)" }}
        >
          Reset
        </button>
      </div>

      <SliceResults total={total} n={slice.n} late={slice.late} metrics={slice.metrics} curves={slice.curves} />
    </>
  );
}

// Hosted: one filter at a time, read from slices pre-computed by the export.
// No per-flight data is published.
const DIMENSIONS: Array<{ value: ExploreSlice["dimension"]; label: string }> = [
  { value: "all", label: "Nothing (all test flights)" },
  { value: "month", label: "Month" },
  { value: "carrier", label: "Carrier" },
  { value: "hour", label: "Scheduled departure" },
  { value: "inbound", label: "Inbound aircraft at the cutoff" },
  { value: "weather", label: "Weather at the cutoff" },
  { value: "first_flight", label: "First flight of the day" },
];

function valueLabel(dimension: ExploreSlice["dimension"], value: string, n: number): string {
  const named = {
    month: () => monthLabel(value),
    carrier: () => carrierLabel(value),
    hour: () => HOUR_BANDS.find((b) => b.value === value)?.label,
    inbound: () => INBOUND.find((b) => b.value === value)?.label,
    weather: () => WEATHER.find((b) => b.value === value)?.label,
    first_flight: () => FIRST_FLIGHT.find((b) => b.value === value)?.label,
    all: () => "All",
  }[dimension]();
  return `${named ?? value}, ${count(n)}`;
}

function toMetrics(slice: ExploreSlice): Record<string, Metrics> {
  return Object.fromEntries(Object.entries(slice.metrics ?? {}).map(([model, m]) => [model, {
    n: slice.n, posRate: slice.late / slice.n, rocAuc: m.roc_auc, prAuc: m.pr_auc, brier: m.brier, logLoss: m.log_loss,
  }]));
}

function PublicExplore() {
  const data = useData<ExploreSlices>("explore_slices.json");
  const [dimension, setDimension] = useState<ExploreSlice["dimension"]>("all");
  const [value, setValue] = useState("all");

  if (!data.data) return <Status error={data.error} what="pre-computed slices" />;
  const { slices, total } = data.data;
  const options = slices.filter((s) => s.dimension === dimension);
  const slice = options.find((s) => s.value === value) ?? options[0];
  const curves = slice.roc && slice.calibration ? buildCurves(
    (key) => (slice.roc?.[key] ?? []).map(([fpr, tpr]) => ({ fpr, tpr })),
    (key) => (slice.calibration?.[key] ?? []).map(([predicted, observed, n]) => ({ predicted, observed, n })),
  ) : null;
  const choose = (next: ExploreSlice["dimension"]) => {
    setDimension(next);
    setValue(slices.find((s) => s.dimension === next)?.value ?? "all");
  };

  return (
    <>
      <PageHeader title="Explore the test flights">
        Pick one way to slice the {count(total)} test flights and see how each model does on that group.
      </PageHeader>

      <div className="flex flex-wrap items-end gap-3">
        <Select label="Slice by" value={dimension} options={DIMENSIONS} onChange={choose} />
        {dimension !== "all" && (
          <Select
            label="Group (flights)"
            value={slice.value}
            options={options.map((s) => ({ value: s.value, label: valueLabel(s.dimension, s.value, s.n) }))}
            onChange={setValue}
          />
        )}
      </div>

      <Notice>
        This public version shows one filter at a time, computed in advance from the evaluation. Flight-level
        data is not published.
      </Notice>

      <SliceResults total={total} n={slice.n} late={slice.late} metrics={toMetrics(slice)} curves={curves} />
    </>
  );
}
