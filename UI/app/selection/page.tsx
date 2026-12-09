"use client";

import { useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Notice, PageHeader, Select, Status } from "@/components/Basics";
import { ChartCard, DataTable } from "@/components/ChartCard";
import { ChartTooltip, axisProps, gridProps } from "@/components/ChartTooltip";
import { type Meta, type Selection, useData } from "@/lib/data";
import { fixed } from "@/lib/format";
import { niceAxis } from "@/lib/scale";

// More leaves = a more complex tree = a darker step of one blue ramp (ordinal, validated).
const LEAVES = [
  { value: 7, color: "var(--ordinal-1)" },
  { value: 15, color: "var(--ordinal-2)" },
  { value: 31, color: "var(--ordinal-3)" },
];

export default function SelectionPage() {
  const meta = useData<Meta>("meta.json");
  const available = meta.data?.available.selection ?? false;
  const selection = useData<Selection>("selection.json", available);
  const [minLeaf, setMinLeaf] = useState("200");

  if (meta.data && !available) {
    return (
      <Notice>
        No model-selection results were exported. Run <code>uv run python scripts/04_select.py</code>, then{" "}
        <code>scripts/10_export_dashboard.py</code>.
      </Notice>
    );
  }
  if (!selection.data) return <Status error={meta.error ?? selection.error} what="selection results" />;

  const hgb = selection.data.candidates.filter((c) => c.model === "hgb");
  const lr = selection.data.candidates.filter((c) => c.model === "lr").sort((a, b) => a.log_loss - b.log_loss);
  const chosen = selection.data.chosen?.hgb;
  const rates = [...new Set(hgb.map((c) => c.learning_rate!))].sort();
  const trees = [...new Set(hgb.map((c) => c.max_iter!))].sort((a, b) => a - b);
  const shown = hgb.filter((c) => String(c.min_samples_leaf) === minLeaf);
  const axis = niceAxis(shown.map((c) => c.log_loss));
  const ranked = [...hgb].sort((a, b) => a.log_loss - b.log_loss);
  const tieRange = ranked.length >= 10 ? ranked[9].log_loss - ranked[0].log_loss : null;

  const panel = (rate: number) =>
    trees.map((t) => {
      const row: Record<string, number | null> = { trees: t };
      for (const leaves of LEAVES) {
        row[`l${leaves.value}`] =
          shown.find((c) => c.learning_rate === rate && c.max_iter === t && c.max_leaf_nodes === leaves.value)?.log_loss ?? null;
      }
      return row;
    });

  return (
    <>
      <PageHeader title="How the settings were chosen">
        Every candidate was trained on all months before each 2024 month and scored on that month (2024 only; the
        test months were never used). The criterion is the mean monthly log loss: lower is better.
      </PageHeader>
      <div className="flex flex-wrap gap-3">
        <Select
          label="Minimum flights per leaf"
          value={minLeaf}
          options={[{ value: "50", label: "50" }, { value: "200", label: "200" }]}
          onChange={setMinLeaf}
        />
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        {rates.map((rate) => (
          <ChartCard
            key={rate}
            title={`Boosted trees, learning rate ${rate}`}
            subtitle="Mean 2024 log loss against the number of trees (same y-axis in both panels)."
            legend={LEAVES.map((l) => ({ label: `${l.value} leaves`, color: l.color }))}
            table={
              <DataTable
                rows={panel(rate)}
                columns={[
                  { label: "Trees", value: (r) => String(r.trees), numeric: true },
                  ...LEAVES.map((l) => ({ label: `${l.value} leaves`, value: (r: Record<string, number | null>) => fixed(r[`l${l.value}`], 4), numeric: true })),
                ]}
              />
            }
          >
            <ResponsiveContainer width="100%" height={280}>
              <LineChart data={panel(rate)} margin={{ top: 16, right: 16, left: 8, bottom: 0 }}>
                <CartesianGrid {...gridProps} />
                <XAxis dataKey="trees" type="number" domain={["dataMin", "dataMax"]} ticks={trees} {...axisProps} padding={{ left: 12, right: 12 }} />
                <YAxis domain={axis.domain} ticks={axis.ticks} {...axisProps} width={56} tickFormatter={axis.format} />
                <Tooltip
                  cursor={{ stroke: "var(--axis)" }}
                  content={(props) => <ChartTooltip {...props} formatLabel={(v) => `${v} trees`} formatValue={(v) => v.toFixed(4)} />}
                />
                {LEAVES.map((l) => (
                  <Line key={l.value} dataKey={`l${l.value}`} name={`${l.value} leaves`} stroke={l.color} strokeWidth={2}
                    dot={{ r: 4, fill: l.color, stroke: "var(--surface-1)", strokeWidth: 2 }} isAnimationActive={false} />
                ))}
                {chosen && chosen.learning_rate === rate && String(chosen.min_samples_leaf) === minLeaf && (
                  <ReferenceDot
                    x={chosen.max_iter}
                    y={shown.find((c) => c.learning_rate === rate && c.max_iter === chosen.max_iter && c.max_leaf_nodes === chosen.max_leaf_nodes)?.log_loss}
                    r={7}
                    fill="none"
                    stroke="var(--text-primary)"
                    strokeWidth={1.5}
                    label={{ value: "chosen", position: "top", fill: "var(--text-primary)", fontSize: 12 }}
                  />
                )}
              </LineChart>
            </ResponsiveContainer>
          </ChartCard>
        ))}
      </div>

      {tieRange !== null && (
        <Notice>
          The ten best settings lie within {fixed(tieRange, 4)} of each other in mean log loss, far less than the
          month-to-month spread ({fixed(ranked[0].log_loss_sd, 3)}). Too few trees underfit and many large trees overfit,
          but among the top settings the choice makes no practical difference.
        </Notice>
      )}

      <div className="grid gap-6 md:grid-cols-2">
        <ChartCard title="Ten best boosted-tree settings">
          <DataTable
            rows={ranked.slice(0, 10)}
            columns={[
              { label: "Rate", value: (c) => String(c.learning_rate), numeric: true },
              { label: "Leaves", value: (c) => String(c.max_leaf_nodes), numeric: true },
              { label: "Min leaf", value: (c) => String(c.min_samples_leaf), numeric: true },
              { label: "Trees", value: (c) => String(c.max_iter), numeric: true },
              { label: "Log loss", value: (c) => fixed(c.log_loss, 4), numeric: true },
            ]}
          />
        </ChartCard>
        <ChartCard title="Logistic regression">
          <DataTable
            rows={lr}
            columns={[
              { label: "Regularisation C", value: (c) => String(c.C), numeric: true },
              { label: "Log loss", value: (c) => fixed(c.log_loss, 4), numeric: true },
              { label: "Brier", value: (c) => fixed(c.brier, 4), numeric: true },
            ]}
          />
        </ChartCard>
      </div>
    </>
  );
}
