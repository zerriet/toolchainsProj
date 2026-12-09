"use client";

import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Notice, StatTile } from "@/components/Basics";
import { ChartCard, DataTable } from "@/components/ChartCard";
import { ChartTooltip, axisProps, gridProps } from "@/components/ChartTooltip";
import { count, fixed, percent, signed } from "@/lib/format";
import type { CalibrationBin, Metrics, RocPoint } from "@/lib/metrics";
import { FAMILY, HEADLINE, HEADLINE_LR, modelLabel } from "@/lib/models";
import { type Axis, niceAxis, unitAxis } from "@/lib/scale";

// The Explore page's results for one slice. The local page computes the inputs
// from every flight in the browser; the hosted page reads them pre-computed.
export const COMPARED = [
  { key: HEADLINE, name: `${FAMILY.hgb.label}, all tiers`, color: FAMILY.hgb.color },
  { key: HEADLINE_LR, name: `${FAMILY.lr.label}, all tiers`, color: FAMILY.lr.color },
  { key: "baseline", name: FAMILY.baseline.label, color: FAMILY.baseline.color },
];
export const MIN_FLIGHTS = 200;
export const MIN_LATE = 10;

type Series<P> = (typeof COMPARED)[number] & { points: P[] };
export interface Curves {
  roc: Series<RocPoint>[];
  calibration: Series<CalibrationBin>[];
  axis: Axis;
}

export function buildCurves(roc: (key: string) => RocPoint[], calibration: (key: string) => CalibrationBin[]): Curves {
  const calibrationSeries = COMPARED.filter((s) => s.key !== HEADLINE_LR).map((s) => ({ ...s, points: calibration(s.key) }));
  // One axis for both directions, so the diagonal really is "predicted = observed".
  const axis = niceAxis(calibrationSeries.flatMap((s) => s.points.flatMap((p) => [p.predicted, p.observed])), 5, [0]);
  return { roc: COMPARED.map((s) => ({ ...s, points: roc(s.key) })), calibration: calibrationSeries, axis };
}

export function SliceResults({ total, n, late, metrics, curves }: {
  total: number;
  n: number;
  late: number;
  metrics: Record<string, Metrics>;
  curves: Curves | null;
}) {
  const best = metrics[HEADLINE];
  const base = metrics.baseline;
  const tooFew = n < MIN_FLIGHTS || late < MIN_LATE;
  return (
    <>
      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Flights in this slice" value={count(n)} hint={percent(n / total) + " of all test flights"} />
        <StatTile label="Departed 15+ min late" value={percent(n ? late / n : null)} hint={`${count(late)} flights`} />
        <StatTile
          label="ROC-AUC, boosted trees (all tiers)"
          value={fixed(best?.rocAuc)}
          delta={
            best?.rocAuc != null && base?.rocAuc != null
              ? { text: `${signed(best.rocAuc - base.rocAuc)} vs baseline`, good: best.rocAuc >= base.rocAuc }
              : null
          }
        />
        <StatTile label="PR-AUC, boosted trees" value={fixed(best?.prAuc)} hint={`chance level = late share (${percent(n ? late / n : null)})`} />
      </section>

      {tooFew && (
        <Notice tone="warning">
          This slice has {count(n)} flights ({count(late)} late). Metrics on fewer than {MIN_FLIGHTS} flights or{" "}
          {MIN_LATE} late flights are too noisy to read, so the curves are hidden.
        </Notice>
      )}

      {curves && !tooFew && (
        <div className="grid gap-6 md:grid-cols-2">
          <ChartCard
            title="ROC curves for this slice"
            subtitle="Higher and further left is better; the diagonal is guessing."
            legend={curves.roc.map((s) => ({ label: `${s.name} (${fixed(metrics[s.key]?.rocAuc)})`, color: s.color }))}
            table={
              <DataTable
                rows={curves.roc}
                columns={[
                  { label: "Model", value: (s) => s.name },
                  { label: "ROC-AUC", value: (s) => fixed(metrics[s.key]?.rocAuc), numeric: true },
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

      {Object.keys(metrics).length > 0 && (
        <ChartCard
          title="Every model on this slice"
          subtitle={Object.keys(metrics).some((m) => m.includes("LEAKY"))
            ? "Leaky control rows use information from after the cutoff; they are a comparison, not a usable model."
            : undefined}
        >
          <DataTable
            rows={Object.keys(metrics)}
            columns={[
              { label: "Model", value: (m) => modelLabel(m) },
              { label: "ROC-AUC", value: (m) => fixed(metrics[m].rocAuc), numeric: true },
              { label: "PR-AUC", value: (m) => fixed(metrics[m].prAuc), numeric: true },
              { label: "Brier", value: (m) => fixed(metrics[m].brier), numeric: true },
              { label: "Log loss", value: (m) => fixed(metrics[m].logLoss), numeric: true },
            ]}
          />
        </ChartCard>
      )}
    </>
  );
}
