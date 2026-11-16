"use client";

import {
  CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { Notice, PageHeader, Status } from "@/components/Basics";
import { ChartCard, DataTable } from "@/components/ChartCard";
import { ChartTooltip, axisProps, gridProps } from "@/components/ChartTooltip";
import { type Llm, type LlmRow, type Meta, useData } from "@/lib/data";
import { count, fixed, percent } from "@/lib/format";
import { FAMILY } from "@/lib/models";
import { unitAxis } from "@/lib/scale";

// LLM sizes take categorical slots 3-7 in a fixed order (validated for line
// charts); slots 1-2 and grey already mean trees, logistic regression, baseline.
const LLM_COLORS = ["var(--series-3)", "var(--series-4)", "var(--series-5)", "var(--series-6)", "var(--series-7)"];
const REFERENCES = [
  { key: "hgb__t4_weather", label: `${FAMILY.hgb.label}`, color: FAMILY.hgb.color },
  { key: "lr__t4_weather", label: `${FAMILY.lr.label}`, color: FAMILY.lr.color },
  { key: "baseline", label: FAMILY.baseline.label, color: FAMILY.baseline.color },
];

const interval = (row: LlmRow) =>
  row.roc_auc_lo == null ? "" : `${fixed(row.roc_auc_lo)} to ${fixed(row.roc_auc_hi)}`;

export default function LlmPage() {
  const meta = useData<Meta>("meta.json");
  const available = meta.data?.available.llm ?? false;
  const llm = useData<Llm>("llm.json", available);

  if (meta.data && !available) {
    return (
      <Notice>
        No LLM results were exported. Run <code>uv run python scripts/08_llm_icl.py --test --models gemma4:26b</code>{" "}
        (needs Ollama), then <code>scripts/10_export_dashboard.py</code>.
      </Notice>
    );
  }
  if (!llm.data) return <Status error={meta.error ?? llm.error} what="LLM results" />;

  const main = llm.data.summary.filter((r) => !r.model.includes("@"));
  const thinking = llm.data.summary.filter((r) => r.model.includes("@think_subset") && r.llm_model);
  const references = REFERENCES.map((ref) => ({ ...ref, row: main.find((r) => r.model === ref.key) }));
  const llmRuns = main.filter((r) => r.llm_model && r.think === "off");
  const sizes = [...new Set(llmRuns.map((r) => r.llm_model as string))];
  const shots = [...new Set(llmRuns.map((r) => r.k as number))].sort((a, b) => a - b);
  const chartRows = shots.map((k) => {
    const row: Record<string, number | string | null> = { k: String(k) };
    for (const size of sizes) row[size] = llmRuns.find((r) => r.llm_model === size && r.k === k)?.roc_auc ?? null;
    return row;
  });
  const flights = main[0]?.n ?? 0;

  return (
    <>
      <PageHeader title="Can a general LLM rank delay risk without training?">
        Local Gemma models get the same honest features as the trees, written as CSV rows, plus a few labelled
        example flights from the months before, and return a probability. They are compared on the same flights.
      </PageHeader>

      {llm.data.test_run && (
        <Notice tone="warning">
          These are results from a <strong>test run</strong> ({count(flights)} flights, from{" "}
          <code>{llm.data.source}</code>). With so few flights the intervals span almost everything and the trained
          models can score a perfect 1.0 by chance: use this page to check the plumbing, not to compare models. Run{" "}
          <code>scripts/08_llm_icl.py</code> without <code>--test</code> for real numbers.
        </Notice>
      )}

      <ChartCard
        title="ROC-AUC against the number of examples in the prompt (thinking off)"
        subtitle={`${count(flights)} test flights. Horizontal lines: trained models on the same flights.`}
        legend={[
          ...sizes.map((size, i) => ({ label: size, color: LLM_COLORS[i % LLM_COLORS.length] })),
          ...references.filter((r) => r.row).map((r) => ({ label: `${r.label} (${fixed(r.row?.roc_auc)})`, color: r.color })),
        ]}
        table={
          <DataTable
            rows={main}
            columns={[
              { label: "Model", value: (r) => (r.llm_model ? `${r.llm_model}, ${r.k} examples` : r.model) },
              { label: "ROC-AUC", value: (r) => fixed(r.roc_auc), numeric: true },
              { label: "95% CI", value: interval, numeric: true },
              { label: "Brier", value: (r) => fixed(r.brier), numeric: true },
              { label: "Flights", value: (r) => count(r.n), numeric: true },
            ]}
          />
        }
      >
        <ResponsiveContainer width="100%" height={320}>
          <LineChart data={chartRows} margin={{ top: 8, right: 24, left: 0, bottom: 16 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="k" {...axisProps} padding={{ left: 32, right: 32 }} label={{ value: "Examples in the prompt", position: "insideBottom", offset: -8 }} />
            <YAxis domain={unitAxis.domain} ticks={unitAxis.ticks} {...axisProps} width={48} tickFormatter={unitAxis.format} />
            <ReferenceLine y={0.5} stroke="var(--axis)" label={{ value: "chance", position: "insideBottomLeft", fontSize: 12 }} />
            {references.map((ref) =>
              ref.row ? <ReferenceLine key={ref.key} y={ref.row.roc_auc} stroke={ref.color} strokeWidth={1.5} /> : null,
            )}
            <Tooltip
              cursor={{ stroke: "var(--axis)" }}
              content={(props) => <ChartTooltip {...props} formatLabel={(v) => `${v} examples`} />}
            />
            {sizes.map((size, i) => (
              <Line key={size} dataKey={size} name={size} stroke={LLM_COLORS[i % LLM_COLORS.length]} strokeWidth={2}
                dot={{ r: 4, fill: LLM_COLORS[i % LLM_COLORS.length], stroke: "var(--surface-1)", strokeWidth: 2 }} isAnimationActive={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </ChartCard>

      {thinking.length > 0 && (
        <ChartCard
          title="Thinking budget (subset of flights)"
          subtitle="Thinking on means the model may reason for up to the stated number of tokens before answering."
        >
          <DataTable
            rows={thinking}
            columns={[
              { label: "Model", value: (r) => r.llm_model ?? "" },
              { label: "Examples", value: (r) => String(r.k), numeric: true },
              { label: "Thinking", value: (r) => (r.think === "off" ? "off" : `${r.think} tokens`) },
              { label: "ROC-AUC", value: (r) => fixed(r.roc_auc), numeric: true },
              { label: "Seconds per flight", value: (r) => fixed(r.sec_per_pred, 1), numeric: true },
              { label: "Flights", value: (r) => count(r.n), numeric: true },
            ]}
          />
        </ChartCard>
      )}

      <ChartCard title="Cost and reply quality (thinking off)">
        <DataTable
          rows={llmRuns}
          columns={[
            { label: "Model", value: (r) => r.llm_model ?? "" },
            { label: "Examples", value: (r) => String(r.k), numeric: true },
            { label: "Seconds per flight", value: (r) => fixed(r.sec_per_pred, 2), numeric: true },
            { label: "Unparsed replies", value: (r) => percent(r.unparsed ?? 0, 0), numeric: true },
          ]}
        />
      </ChartCard>
    </>
  );
}
