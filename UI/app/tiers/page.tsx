"use client";

import { useState } from "react";
import {
  Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { PageHeader, Select, StatTile, Status } from "@/components/Basics";
import { ChartCard, DataTable } from "@/components/ChartCard";
import { ChartTooltip, axisProps, gridProps } from "@/components/ChartTooltip";
import { type SummaryRow, useData } from "@/lib/data";
import { fixed, signed } from "@/lib/format";
import { FAMILY, LEAKY, TIERS, modelLabel } from "@/lib/models";
import { useNarrow } from "@/lib/useNarrow";
import { niceAxis } from "@/lib/scale";

type Metric = "roc_auc" | "pr_auc" | "brier" | "log_loss";
const METRICS: Array<{ value: Metric; label: string; higherIsBetter: boolean }> = [
  { value: "roc_auc", label: "ROC-AUC (ranking)", higherIsBetter: true },
  { value: "pr_auc", label: "PR-AUC (finding late flights)", higherIsBetter: true },
  { value: "brier", label: "Brier score (lower is better)", higherIsBetter: false },
  { value: "log_loss", label: "Log loss (lower is better)", higherIsBetter: false },
];

const dot = (color: string) => ({ r: 4, fill: color, stroke: "var(--surface-1)", strokeWidth: 2 });

export default function Tiers() {
  const summary = useData<SummaryRow[]>("summary_binary.json");
  const [metric, setMetric] = useState<Metric>("roc_auc");
  const narrow = useNarrow();
  if (!summary.data) return <Status error={summary.error} />;

  const rows = summary.data;
  const get = (model: string) => rows.find((r) => r.model === model);
  const baseline = get("baseline");
  const tierRows = TIERS.map((tier) => ({
    tier: narrow ? tier.short : tier.label,
    hgb: get(`hgb__${tier.key}`)?.[metric] ?? null,
    lr: get(`lr__${tier.key}`)?.[metric] ?? null,
  }));
  const gains = TIERS.map((tier, index) => {
    const current = get(`hgb__${tier.key}`)?.roc_auc ?? 0;
    const previous = index === 0 ? baseline?.roc_auc ?? 0 : get(`hgb__${TIERS[index - 1].key}`)?.roc_auc ?? 0;
    return { tier: narrow ? tier.short : tier.label, gain: current - previous };
  });
  const morning = TIERS.map((tier) => ({
    tier: narrow ? tier.short : tier.label,
    before: get(`hgb__${tier.key}`)?.roc_auc_before_9am ?? null,
    after: get(`hgb__${tier.key}`)?.roc_auc_after_9am ?? null,
  }));
  const metricInfo = METRICS.find((m) => m.value === metric)!;
  const mainAxis = niceAxis([...tierRows.flatMap((r) => [r.hgb, r.lr]), baseline?.[metric]]);
  const gainAxis = niceAxis(gains.map((g) => g.gain), 5, [0]);
  const morningAxis = niceAxis(morning.flatMap((r) => [r.before, r.after]));
  const leakyGap = (family: "hgb" | "lr") =>
    (get(`${family}__${LEAKY.key}`)?.roc_auc ?? NaN) - (get(`${family}__t4_weather`)?.roc_auc ?? NaN);

  return (
    <>
      <PageHeader title="What each kind of information adds">
        Models are fitted on cumulative tiers: the schedule alone, then what has happened at PIT today, then the
        inbound aircraft, then the weather. Every feature is cut at two hours before departure.
      </PageHeader>

      <div className="flex flex-wrap gap-3">
        <Select label="Metric" value={metric} options={METRICS} onChange={setMetric} />
      </div>

      <ChartCard
        title={`${metricInfo.label} by tier`}
        subtitle={`The grey line is the hour × carrier baseline (${fixed(baseline?.[metric])}).`}
        legend={[
          { label: FAMILY.hgb.label, color: FAMILY.hgb.color },
          { label: FAMILY.lr.label, color: FAMILY.lr.color },
          { label: FAMILY.baseline.label, color: FAMILY.baseline.color },
        ]}
        table={
          <DataTable
            rows={tierRows}
            columns={[
              { label: "Tier", value: (r) => r.tier },
              { label: FAMILY.hgb.label, value: (r) => fixed(r.hgb), numeric: true },
              { label: FAMILY.lr.label, value: (r) => fixed(r.lr), numeric: true },
              { label: "Baseline", value: () => fixed(baseline?.[metric]), numeric: true },
            ]}
          />
        }
      >
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={tierRows} margin={{ top: 8, right: 24, left: 0, bottom: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="tier" interval={0} {...axisProps} padding={narrow ? { left: 24, right: 24 } : { left: 40, right: 40 }} />
            <YAxis {...axisProps} width={48} domain={mainAxis.domain} ticks={mainAxis.ticks} tickFormatter={mainAxis.format} />
            <Tooltip cursor={{ stroke: "var(--axis)" }} content={(props) => <ChartTooltip {...props} />} />
            {baseline && (
              <ReferenceLine y={baseline[metric]} stroke="var(--muted)" strokeWidth={1.5} ifOverflow="extendDomain" />
            )}
            <Line isAnimationActive={false} type="linear" dataKey="hgb" name={FAMILY.hgb.label} stroke={FAMILY.hgb.color} strokeWidth={2} dot={dot(FAMILY.hgb.color)} activeDot={{ r: 5 }} />
            <Line isAnimationActive={false} type="linear" dataKey="lr" name={FAMILY.lr.label} stroke={FAMILY.lr.color} strokeWidth={2} dot={dot(FAMILY.lr.color)} activeDot={{ r: 5 }} />
          </LineChart>
        </ResponsiveContainer>
      </ChartCard>

      <div className="grid gap-6 md:grid-cols-2">
        <ChartCard
          title="ROC-AUC gained by adding each tier (boosted trees)"
          subtitle="The first bar is the gain over the baseline; each next bar is the gain over the tier before."
          table={
            <DataTable
              rows={gains}
              columns={[
                { label: "Tier added", value: (r) => r.tier },
                { label: "ROC-AUC gain", value: (r) => signed(r.gain), numeric: true },
              ]}
            />
          }
        >
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={gains} margin={{ top: 20, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid {...gridProps} />
              <XAxis dataKey="tier" interval={0} {...axisProps} />
              <YAxis {...axisProps} width={48} domain={gainAxis.domain} ticks={gainAxis.ticks} tickFormatter={gainAxis.format} />
              <Tooltip cursor={{ fill: "var(--wash)" }} content={(props) => <ChartTooltip {...props} formatValue={(v) => signed(v)} />} />
              <Bar isAnimationActive={false} dataKey="gain" name="ROC-AUC gain" fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={24}>
                <LabelList dataKey="gain" position="top" formatter={(v) => signed(Number(v))} fill="var(--text-secondary)" fontSize={12} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Morning flights are harder (boosted trees, ROC-AUC)"
          subtitle="AUC within each subset. Before 09:00 little has happened at PIT yet and many aircraft have no inbound leg."
          legend={[
            { label: "09:00 and later", color: "var(--ordinal-3)" },
            { label: "Before 09:00", color: "var(--ordinal-1)" },
          ]}
          table={
            <DataTable
              rows={morning}
              columns={[
                { label: "Tier", value: (r) => r.tier },
                { label: "Before 09:00", value: (r) => fixed(r.before), numeric: true },
                { label: "09:00 and later", value: (r) => fixed(r.after), numeric: true },
              ]}
            />
          }
        >
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={morning} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid {...gridProps} />
              <XAxis dataKey="tier" interval={0} {...axisProps} padding={narrow ? { left: 24, right: 24 } : { left: 32, right: 32 }} />
              <YAxis {...axisProps} width={48} domain={morningAxis.domain} ticks={morningAxis.ticks} tickFormatter={morningAxis.format} />
              <Tooltip cursor={{ stroke: "var(--axis)" }} content={(props) => <ChartTooltip {...props} />} />
              <Line isAnimationActive={false} dataKey="after" name="09:00 and later" stroke="var(--ordinal-3)" strokeWidth={2} dot={dot("var(--ordinal-3)")} />
              <Line isAnimationActive={false} dataKey="before" name="Before 09:00" stroke="var(--ordinal-1)" strokeWidth={2} dot={dot("var(--ordinal-1)")} />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>

      <section className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <StatTile
          label="Leaky control vs honest model, boosted trees"
          value={signed(leakyGap("hgb"))}
          hint="ROC-AUC a model would gain by (illegally) using information from after the cutoff"
        />
        <StatTile
          label="Leaky control vs honest model, logistic regression"
          value={signed(leakyGap("lr"))}
          hint="Same comparison; the size of the leak these timing rules prevent"
        />
      </section>

      <ChartCard title="All models on the test months" subtitle="CI = 95% interval of the ROC-AUC gain over the baseline, resampling whole days.">
        <DataTable
          rows={rows}
          columns={[
            { label: "Model", value: (r) => modelLabel(r.model) },
            { label: "ROC-AUC", value: (r) => fixed(r.roc_auc), numeric: true },
            { label: "PR-AUC", value: (r) => fixed(r.pr_auc), numeric: true },
            { label: "Brier", value: (r) => fixed(r.brier), numeric: true },
            { label: "Log loss", value: (r) => fixed(r.log_loss), numeric: true },
            { label: "Monthly SD", value: (r) => fixed(r.roc_auc_fold_sd), numeric: true },
            {
              label: "Gain CI",
              value: (r) => (r.d_roc_auc_lo == null ? "" : `${fixed(r.d_roc_auc_lo)} to ${fixed(r.d_roc_auc_hi)}`),
              numeric: true,
            },
          ]}
        />
      </ChartCard>
    </>
  );
}
