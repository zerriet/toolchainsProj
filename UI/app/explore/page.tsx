"use client";

import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Notice, PageHeader, Select, StatTile, Status } from "@/components/Basics";
import { ChartCard, DataTable } from "@/components/ChartCard";
import { ChartTooltip, axisProps, gridProps } from "@/components/ChartTooltip";
import { type Flights, useData } from "@/lib/data";
import { count, fixed, monthLabel, percent, signed } from "@/lib/format";
import { type Metrics, allMetrics, calibration, rocCurve } from "@/lib/metrics";
import { FAMILY, HEADLINE, HEADLINE_LR, modelLabel } from "@/lib/models";
import { niceAxis, unitAxis } from "@/lib/scale";

const COMPARED = [
  { key: HEADLINE, name: `${FAMILY.hgb.label}, all tiers`, color: FAMILY.hgb.color },
  { key: HEADLINE_LR, name: `${FAMILY.lr.label}, all tiers`, color: FAMILY.lr.color },
  { key: "baseline", name: FAMILY.baseline.label, color: FAMILY.baseline.color },
];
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
const MIN_FLIGHTS = 200;

function inBand(hour: number, band: string): boolean {
  if (band === "early") return hour < 9;
  if (band === "late_morning") return hour >= 9 && hour < 12;
  if (band === "afternoon") return hour >= 12 && hour < 17;
  if (band === "evening") return hour >= 17;
  return true;
}

export default function Explore() {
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
    return [...tally.entries()].sort((a, b) => b[1] - a[1]).map(([c, n]) => ({ value: c, label: `${c} (${count(n)})` }));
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
    return { index, y, metrics, probs };
  }, [flights.data, months, monthOptions, from, to, carrier, band, inbound, weather, firstFlight]);

  const curves = useMemo(() => {
    if (!slice || slice.index.length < MIN_FLIGHTS) return null;
    const calibrationSeries = COMPARED.filter((s) => s.key !== HEADLINE_LR).map((s) => ({
      ...s,
      points: calibration(slice.y, slice.probs[s.key]),
    }));
    // One axis for both directions, so the diagonal really is "predicted = observed".
    const axis = niceAxis(calibrationSeries.flatMap((s) => s.points.flatMap((p) => [p.predicted, p.observed])), 5, [0]);
    return {
      roc: COMPARED.map((s) => ({ ...s, points: rocCurve(slice.y, slice.probs[s.key]) })),
      calibration: calibrationSeries,
      axis,
    };
  }, [slice]);

  if (!flights.data || !slice) return <Status error={flights.error} what="per-flight results" />;
  const total = flights.data.y.length;
  const best = slice.metrics[HEADLINE];
  const base = slice.metrics.baseline;
  const positives = slice.y.reduce((a, b) => a + b, 0);
  const tooFew = slice.index.length < MIN_FLIGHTS || positives < 10;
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
        <Select
          label="Weather at the cutoff"
          value={weather}
          options={[{ value: "all", label: "Any" }, { value: "bad", label: "Rain, snow, storm or fog" }, { value: "clear", label: "None of those" }]}
          onChange={setWeather}
        />
        <Select
          label="First flight of the day"
          value={firstFlight}
          options={[{ value: "all", label: "Any" }, { value: "yes", label: "Yes" }, { value: "no", label: "No" }]}
          onChange={setFirstFlight}
        />
        <button
          type="button"
          onClick={reset}
          className="rounded-md px-3 py-1.5 text-sm"
          style={{ border: "1px solid var(--border)", color: "var(--text-secondary)" }}
        >
          Reset
        </button>
      </div>

      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Flights in this slice" value={count(slice.index.length)} hint={percent(slice.index.length / total) + " of all test flights"} />
        <StatTile label="Departed 15+ min late" value={percent(best?.posRate)} hint={`${count(positives)} flights`} />
        <StatTile
          label="ROC-AUC, boosted trees (all tiers)"
          value={fixed(best?.rocAuc)}
          delta={
            best?.rocAuc != null && base?.rocAuc != null
              ? { text: `${signed(best.rocAuc - base.rocAuc)} vs baseline`, good: best.rocAuc >= base.rocAuc }
              : null
          }
        />
        <StatTile label="PR-AUC, boosted trees" value={fixed(best?.prAuc)} hint={`chance level = late share (${percent(best?.posRate)})`} />
      </section>

      {tooFew && (
        <Notice tone="warning">
          This slice has {count(slice.index.length)} flights ({count(positives)} late). Metrics on fewer than{" "}
          {MIN_FLIGHTS} flights or 10 late flights are too noisy to read, so the curves are hidden.
        </Notice>
      )}

      {curves && (
        <div className="grid gap-6 md:grid-cols-2">
          <ChartCard
            title="ROC curves for this slice"
            subtitle="Higher and further left is better; the diagonal is guessing."
            legend={curves.roc.map((s) => ({ label: `${s.name} (${fixed(slice.metrics[s.key]?.rocAuc)})`, color: s.color }))}
            table={
              <DataTable
                rows={curves.roc}
                columns={[
                  { label: "Model", value: (s) => s.name },
                  { label: "ROC-AUC", value: (s) => fixed(slice.metrics[s.key]?.rocAuc), numeric: true },
                  { label: "Points", value: (s) => String(s.points.length), numeric: true },
                ]}
              />
            }
          >
            <ResponsiveContainer width="100%" height={320}>
              <LineChart margin={{ top: 8, right: 16, left: 0, bottom: 16 }}>
                <CartesianGrid {...gridProps} vertical />
                <XAxis type="number" dataKey="fpr" domain={unitAxis.domain} ticks={unitAxis.ticks} {...axisProps} tickFormatter={unitAxis.format}
                  label={{ value: "False-alarm rate", position: "insideBottom", offset: -8 }} />
                <YAxis type="number" dataKey="tpr" domain={unitAxis.domain} ticks={unitAxis.ticks} {...axisProps} width={48} tickFormatter={unitAxis.format}
                  label={{ value: "Late flights caught", angle: -90, position: "insideLeft", offset: 12 }} />
                <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--axis)" />
                <Tooltip
                  cursor={{ stroke: "var(--axis)" }}
                  content={(props) => <ChartTooltip {...props} formatLabel={(v) => `False-alarm rate ${Number(v).toFixed(2)}`} formatValue={(v) => `${(v * 100).toFixed(0)}% caught`} />}
                />
                {curves.roc.map((s) => (
                  <Line key={s.key} data={s.points} dataKey="tpr" name={s.name} stroke={s.color} strokeWidth={2} dot={false} isAnimationActive={false} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </ChartCard>

          <ChartCard
            title="Calibration for this slice"
            subtitle="Each dot is a tenth of the flights, ranked by predicted risk. On the diagonal, predictions match how often flights were late."
            legend={curves.calibration.map((s) => ({ label: s.name, color: s.color }))}
            table={
              <DataTable
                rows={curves.calibration.flatMap((s) => s.points.map((p) => ({ name: s.name, ...p })))}
                columns={[
                  { label: "Model", value: (r) => r.name },
                  { label: "Mean predicted", value: (r) => percent(r.predicted), numeric: true },
                  { label: "Observed late", value: (r) => percent(r.observed), numeric: true },
                  { label: "Flights", value: (r) => count(r.n), numeric: true },
                ]}
              />
            }
          >
            <ResponsiveContainer width="100%" height={320}>
              <LineChart margin={{ top: 8, right: 16, left: 0, bottom: 16 }}>
                <CartesianGrid {...gridProps} vertical />
                <XAxis type="number" dataKey="predicted" domain={curves.axis.domain} ticks={curves.axis.ticks} {...axisProps} tickFormatter={(v) => percent(Number(v), 0)}
                  label={{ value: "Predicted chance of 15+ min late", position: "insideBottom", offset: -8 }} />
                <YAxis type="number" dataKey="observed" domain={curves.axis.domain} ticks={curves.axis.ticks} {...axisProps} width={48} tickFormatter={(v) => percent(Number(v), 0)} />
                <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--axis)" ifOverflow="hidden" />
                <Tooltip
                  cursor={{ stroke: "var(--axis)" }}
                  content={(props) => <ChartTooltip {...props} formatLabel={(v) => `Predicted ${percent(Number(v))}`} formatValue={(v) => `${percent(v)} late`} />}
                />
                {curves.calibration.map((s) => (
                  <Line key={s.key} data={s.points} dataKey="observed" name={s.name} stroke={s.color} strokeWidth={2}
                    dot={{ r: 4, fill: s.color, stroke: "var(--surface-1)", strokeWidth: 2 }} isAnimationActive={false} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </ChartCard>
        </div>
      )}

      <ChartCard title="Every model on this slice" subtitle="Leaky control rows use information from after the cutoff; they are a comparison, not a usable model.">
        <DataTable
          rows={Object.keys(slice.metrics)}
          columns={[
            { label: "Model", value: (m) => modelLabel(m) },
            { label: "ROC-AUC", value: (m) => fixed(slice.metrics[m].rocAuc), numeric: true },
            { label: "PR-AUC", value: (m) => fixed(slice.metrics[m].prAuc), numeric: true },
            { label: "Brier", value: (m) => fixed(slice.metrics[m].brier), numeric: true },
            { label: "Log loss", value: (m) => fixed(slice.metrics[m].logLoss), numeric: true },
          ]}
        />
      </ChartCard>
    </>
  );
}
