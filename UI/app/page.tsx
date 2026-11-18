"use client";

import { Bar, BarChart, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Notice, PageHeader, StatTile, Status } from "@/components/Basics";
import { ChartCard, DataTable } from "@/components/ChartCard";
import { ChartTooltip, axisProps } from "@/components/ChartTooltip";
import { type Meta, type Pipeline, type SummaryRow, useData } from "@/lib/data";
import { compact, count, fixed, percent, signed } from "@/lib/format";
import { HEADLINE, LEAKY_HGB } from "@/lib/models";
import { useNarrow } from "@/lib/useNarrow";

// Pipeline steps shown as bars; the nationwide count is far larger, so it is
// quoted in the subtitle instead of stretching the axis.
const FUNNEL = [
  ["BTS rows touching target airports, after validation", "Flights touching PIT"],
  ["Scheduled departures from target airports", "Scheduled PIT departures"],
  ["Operated departures (targets, diverted included)", "Operated departures (targets)"],
  ["  targets with an inbound leg", "…with an inbound aircraft"],
  ["  targets with a usable weather report", "…with a weather report"],
] as const;

export default function Overview() {
  const meta = useData<Meta>("meta.json");
  const summary = useData<SummaryRow[]>("summary_binary.json");
  const pipeline = useData<Pipeline>("pipeline.json", meta.data?.available.pipeline ?? false);
  const narrow = useNarrow();

  if (!meta.data || !summary.data) return <Status error={meta.error ?? summary.error} />;
  const m = meta.data;
  const row = (model: string) => summary.data!.find((r) => r.model === model);
  const best = row(HEADLINE);
  const baseline = row("baseline");
  const leaky = row(LEAKY_HGB);

  const steps = pipeline.data?.steps ?? [];
  const funnel = FUNNEL.flatMap(([step, label]) => {
    const found = steps.find((s) => s.step === step);
    return found ? [{ label, rows: found.rows }] : [];
  });
  const nationwide = steps.find((s) => s.step === "BTS nationwide rows")?.rows;
  const settings = pipeline.data?.manifest?.settings;

  return (
    <>
      <PageHeader title="Is your flight already late?">
        Two hours before a scheduled departure from Pittsburgh (PIT), how well can we predict whether it
        leaves at least 15 minutes late, and how much does each kind of information add?
      </PageHeader>

      <section
        className="flex flex-wrap items-end gap-6 rounded-lg p-6"
        style={{ background: "var(--surface-1)", border: "1px solid var(--border)" }}
      >
        <div>
          <div className="text-sm" style={{ color: "var(--text-secondary)" }}>
            ROC-AUC of the best honest model (boosted trees, all four tiers)
          </div>
          <div className="text-6xl font-semibold leading-tight">{fixed(best?.roc_auc)}</div>
        </div>
        <div className="pb-2 text-sm" style={{ color: "var(--text-secondary)" }}>
          vs {fixed(baseline?.roc_auc)} for the hour × carrier baseline. Gain{" "}
          <span className="font-semibold" style={{ color: "var(--text-primary)" }}>
            {signed(best && baseline ? best.roc_auc - baseline.roc_auc : null)}
          </span>
          {best?.d_roc_auc_lo != null && (
            <>
              {" "}(95% CI {fixed(best.d_roc_auc_lo)} to {fixed(best.d_roc_auc_hi)}, resampling whole days)
            </>
          )}
        </div>
      </section>

      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Test flights" value={compact(m.n_flights)} hint={`${m.n_months} months, ${m.test_months[0]} to ${m.test_months[1]}`} />
        <StatTile label="Departed 15+ min late" value={percent(m.late_rate)} hint="share of test flights" />
        <StatTile
          label="Month-to-month spread"
          value={`± ${fixed(best?.roc_auc_fold_sd)}`}
          hint="SD of the headline model's monthly AUC"
        />
        <StatTile
          label="Leaky control"
          value={fixed(leaky?.roc_auc)}
          hint={`${signed(leaky && best ? leaky.roc_auc - best.roc_auc : null)} if the 2-hour cutoff were ignored`}
        />
      </section>

      {funnel.length > 0 && (
        <ChartCard
          title="Flights at each pipeline step"
          subtitle={
            <>
              From {nationwide ? count(nationwide) : "all"} nationwide BTS records. Cancelled flights count as
              traffic but are not prediction targets; diverted flights are.
            </>
          }
          table={
            <DataTable
              scroll
              rows={steps}
              columns={[
                { label: "Step", value: (s) => s.step.trim() },
                { label: "Rows", value: (s) => count(s.rows), numeric: true },
                { label: "Note", value: (s) => s.note },
              ]}
            />
          }
        >
          <ResponsiveContainer width="100%" height={funnel.length * 44 + 30}>
            <BarChart data={funnel} layout="vertical" margin={{ left: 8, right: 64 }}>
              <XAxis type="number" hide domain={[0, "dataMax"]} />
              <YAxis type="category" dataKey="label" width={narrow ? 130 : 210} {...axisProps} axisLine={false} />
              <Tooltip
                cursor={{ fill: "var(--wash)" }}
                content={(props) => <ChartTooltip {...props} formatValue={(v) => count(v)} />}
              />
              <Bar isAnimationActive={false} dataKey="rows" name="Rows" fill="var(--series-1)" radius={[0, 4, 4, 0]} maxBarSize={24}>
                <LabelList dataKey="rows" position="right" formatter={(v) => count(Number(v))} fill="var(--text-secondary)" fontSize={12} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
      )}

      <section className="grid gap-3 md:grid-cols-2">
        <div className="rounded-lg p-4 text-sm" style={{ background: "var(--surface-1)", border: "1px solid var(--border)" }}>
          <h2 className="mb-2 font-semibold">Timing assumptions</h2>
          {settings ? (
            <ul className="flex flex-col gap-1" style={{ color: "var(--text-secondary)" }}>
              <li>Prediction made {String(settings.prediction_horizon_minutes)} min before scheduled departure</li>
              <li>Observed events count only {String(settings.realtime_lag_minutes_assumed)} min after they happen (publication lag)</li>
              <li>Weather reports at most {String(settings.weather_max_age_minutes_assumed)} min old</li>
              <li>Data months {String(settings.start)} to {String(settings.end)}</li>
            </ul>
          ) : (
            <p style={{ color: "var(--muted)" }}>Pipeline manifest not exported.</p>
          )}
        </div>
        <div className="rounded-lg p-4 text-sm" style={{ background: "var(--surface-1)", border: "1px solid var(--border)" }}>
          <h2 className="mb-2 font-semibold">Provenance</h2>
          <ul className="flex flex-col gap-1" style={{ color: "var(--text-secondary)" }}>
            <li>Exported {new Date(m.generated_utc).toLocaleString()}</li>
            <li>
              Code commit <code className="tabular">{m.commit.slice(0, 10)}</code>
            </li>
            {pipeline.data?.manifest && <li>Feature table built {new Date(pipeline.data.manifest.created_utc).toLocaleString()}</li>}
          </ul>
        </div>
      </section>

      {m.n_months < 20 && (
        <Notice>
          This export covers {m.n_months} test months. The team&apos;s reported results use 20 (2025-01 to 2026-08), so
          absolute numbers here can differ slightly.
        </Notice>
      )}
    </>
  );
}
