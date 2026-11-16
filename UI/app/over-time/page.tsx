"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader, Select, Status } from "@/components/Basics";
import { ChartCard, DataTable } from "@/components/ChartCard";
import { ChartTooltip, axisProps, gridProps } from "@/components/ChartTooltip";
import { type FoldRow, useData } from "@/lib/data";
import { fixed, monthLabel, percent } from "@/lib/format";
import { FAMILY, HEADLINE, HEADLINE_LR } from "@/lib/models";
import { niceAxis } from "@/lib/scale";

type Metric = "roc_auc" | "pr_auc" | "brier" | "log_loss";
const METRICS: Array<{ value: Metric; label: string }> = [
  { value: "roc_auc", label: "ROC-AUC" },
  { value: "pr_auc", label: "PR-AUC" },
  { value: "brier", label: "Brier score (lower is better)" },
  { value: "log_loss", label: "Log loss (lower is better)" },
];
const SERIES = [
  { key: HEADLINE, name: `${FAMILY.hgb.label}, all tiers`, color: FAMILY.hgb.color },
  { key: HEADLINE_LR, name: `${FAMILY.lr.label}, all tiers`, color: FAMILY.lr.color },
  { key: "baseline", name: FAMILY.baseline.label, color: FAMILY.baseline.color },
];

export default function OverTime() {
  const folds = useData<FoldRow[]>("fold_metrics_binary.json");
  const [metric, setMetric] = useState<Metric>("roc_auc");
  if (!folds.data) return <Status error={folds.error} />;

  const months = [...new Set(folds.data.map((r) => r.test_month))].sort();
  const rows = months.map((month) => {
    const entry: Record<string, string | number | null> = { month };
    for (const series of SERIES) {
      entry[series.key] = folds.data!.find((r) => r.test_month === month && r.model === series.key)?.[metric] ?? null;
    }
    const base = folds.data!.find((r) => r.test_month === month && r.model === "baseline");
    entry.late = base?.pos_rate ?? null;
    entry.n = base?.n ?? null;
    return entry;
  });
  const label = METRICS.find((m) => m.value === metric)!.label;
  const axis = niceAxis(rows.flatMap((r) => SERIES.map((s) => r[s.key] as number | null)));

  return (
    <>
      <PageHeader title="Month by month">
        Each test month is predicted by models trained on every earlier month whose labels were already known
        (rolling origin, expanding window). The spread across months is the honest error bar.
      </PageHeader>
      <div className="flex flex-wrap gap-3">
        <Select label="Metric" value={metric} options={METRICS} onChange={setMetric} />
      </div>

      <ChartCard
        title={`${label} per test month`}
        legend={SERIES.map((s) => ({ label: s.name, color: s.color }))}
        table={
          <DataTable
            rows={rows}
            columns={[
              { label: "Month", value: (r) => monthLabel(String(r.month)) },
              ...SERIES.map((s) => ({ label: s.name, value: (r: typeof rows[number]) => fixed(r[s.key] as number | null), numeric: true })),
            ]}
          />
        }
      >
        <ResponsiveContainer width="100%" height={320}>
          <LineChart data={rows} margin={{ top: 8, right: 24, left: 0, bottom: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="month" {...axisProps} padding={{ left: 16, right: 16 }} tickFormatter={(v) => monthLabel(String(v))} />
            <YAxis {...axisProps} width={48} domain={axis.domain} ticks={axis.ticks} tickFormatter={axis.format} />
            <Tooltip
              cursor={{ stroke: "var(--axis)" }}
              content={(props) => <ChartTooltip {...props} formatLabel={(v) => monthLabel(String(v))} />}
            />
            {SERIES.map((s) => (
              <Line isAnimationActive={false}
                key={s.key}
                dataKey={s.key}
                name={s.name}
                stroke={s.color}
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4, stroke: "var(--surface-1)", strokeWidth: 2 }}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </ChartCard>

      <ChartCard
        title="Share of test flights departing 15+ minutes late"
        subtitle="Context for the chart above: summer storms and holiday peaks raise the late share."
        table={
          <DataTable
            rows={rows}
            columns={[
              { label: "Month", value: (r) => monthLabel(String(r.month)) },
              { label: "Flights", value: (r) => String(r.n), numeric: true },
              { label: "Late share", value: (r) => percent(r.late as number), numeric: true },
            ]}
          />
        }
      >
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={rows} margin={{ top: 8, right: 24, left: 0, bottom: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="month" {...axisProps} tickFormatter={(v) => monthLabel(String(v))} />
            <YAxis {...axisProps} width={48} tickFormatter={(v) => percent(Number(v), 0)} />
            <Tooltip
              cursor={{ fill: "var(--wash)" }}
              content={(props) => (
                <ChartTooltip {...props} formatLabel={(v) => monthLabel(String(v))} formatValue={(v) => percent(v)} />
              )}
            />
            <Bar isAnimationActive={false} dataKey="late" name="Late share" fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={24} />
          </BarChart>
        </ResponsiveContainer>
      </ChartCard>
    </>
  );
}
