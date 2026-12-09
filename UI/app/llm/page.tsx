"use client";

import {
  Bar, BarChart, CartesianGrid, Cell, ErrorBar, LabelList, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { Notice, PageHeader, Status } from "@/components/Basics";
import { ChartCard, DataTable } from "@/components/ChartCard";
import { ChartTooltip, axisProps, gridProps } from "@/components/ChartTooltip";
import { type Llm, type LlmMulticlassRow, type LlmRow, type Meta, PUBLIC_SITE, type SummaryRow, useData } from "@/lib/data";
import { count, fixed, percent } from "@/lib/format";
import { FAMILY } from "@/lib/models";
import { niceAxis, unitAxis } from "@/lib/scale";
import { useNarrow } from "@/lib/useNarrow";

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
    if (PUBLIC_SITE || meta.data.unified) return <Pending meta={meta.data} />;
    return (
      <Notice>
        No LLM results were exported. Run <code>uv run python scripts/08_llm_icl.py --test --models gemma4:26b</code>{" "}
        (needs Ollama), then <code>scripts/10_export_dashboard.py</code>.
      </Notice>
    );
  }
  if (!meta.data || !llm.data) return <Status error={meta.error ?? llm.error} what="LLM results" />;
  if (llm.data.config.all_test_flights) return <FullCohort meta={meta.data} llm={llm.data} />;
  return <Sampled llm={llm.data} />;
}

const HEADER = "Can a general LLM rank delay risk without training?";
const gemmaLabel = (model: string | null) =>
  (model ?? "").replace(/^gemma(\d+):(\w+)$/, (_, version, size) => `Gemma ${version} ${size.toUpperCase()}`);

// Full-cohort run is only published once every test flight has a reply.
function Pending({ meta }: { meta: Meta }) {
  return (
    <>
      <PageHeader title={HEADER}>
        A local Gemma model gets the same honest features as the trained models and returns a probability.
      </PageHeader>
      <Notice>
        Gemma is being evaluated on all {count(meta.n_flights)} test flights, the same flights as every other model on
        this site. Its results appear here once every flight has an answer. Earlier results from a smaller sample are
        not shown, so that every comparison uses the same flights.
      </Notice>
    </>
  );
}

// Every model below is scored on exactly the same flights (checked by the export).
function FullCohort({ meta, llm }: { meta: Meta; llm: Llm }) {
  const narrow = useNarrow();
  const summary = useData<SummaryRow[]>("summary_binary.json");
  const multi = useData<Llm<LlmMulticlassRow>>("llm_multiclass.json", meta.available.llm_multiclass ?? false);
  if (llm.cohort && meta.cohort && llm.cohort.sha256 !== meta.cohort.sha256) {
    return <Notice tone="warning">The LLM results were scored on different flights from the other models, so they are not shown.</Notice>;
  }
  const row = (key: string) => llm.summary.find((r) => r.model === key);
  const mlp = summary.data?.find((r) => r.model === "mlp");
  const gemma = llm.summary.filter((r) => r.llm_model && r.think === "off" && !r.model.includes("@"));
  const rows = [
    { label: FAMILY.baseline.label, color: FAMILY.baseline.color, r: row("baseline") },
    { label: FAMILY.lr.label, color: FAMILY.lr.color, r: row("lr__t4_weather") },
    ...(mlp ? [{ label: "MLP (3-seed ensemble)", color: "var(--series-7)", r: { ...mlp, roc_auc_lo: null, roc_auc_hi: null } as Partial<LlmRow> }] : []),
    { label: FAMILY.hgb.label, color: FAMILY.hgb.color, r: row("hgb__t4_weather") },
    ...gemma.map((r) => ({ label: `${gemmaLabel(r.llm_model)}, ${r.k ? `${r.k} examples` : "no examples"}`, color: FAMILY.llm.color, r: r as Partial<LlmRow> })),
  ].filter((x) => x.r?.roc_auc != null).map((x) => ({
    label: x.label, color: x.color, roc_auc: x.r!.roc_auc as number, lo: x.r!.roc_auc_lo ?? null, hi: x.r!.roc_auc_hi ?? null,
    err: x.r!.roc_auc_lo != null && x.r!.roc_auc_hi != null ? [(x.r!.roc_auc as number) - x.r!.roc_auc_lo, x.r!.roc_auc_hi - (x.r!.roc_auc as number)] : null,
  }));
  const axis = niceAxis(rows.flatMap((r) => [r.lo ?? r.roc_auc, r.hi ?? r.roc_auc]), 5, [0.5]);
  const ci = (lo: number | null, hi: number | null) => (lo == null || hi == null ? "—" : `${fixed(lo)} to ${fixed(hi)}`);
  const caption = gemma.map((g) =>
    `${gemmaLabel(g.llm_model)}: ROC-AUC ${fixed(g.roc_auc)} (95% CI ${fixed(g.roc_auc_lo)}–${fixed(g.roc_auc_hi)}); ` +
    `difference from boosted trees ${fixed(g.d_roc_auc_vs_hgb_lo)} to ${fixed(g.d_roc_auc_vs_hgb_hi)}.`).join(" ");
  const multiRows = multi.data?.summary.filter((r) => !String(r.model).includes("@")) ?? [];
  const multiLabel = (r: LlmMulticlassRow) =>
    r.llm_model ? gemmaLabel(r.llm_model) : ({ baseline: FAMILY.baseline.label, lr__t4_weather: FAMILY.lr.label, hgb__t4_weather: FAMILY.hgb.label } as Record<string, string>)[r.model] ?? r.model;
  const num = (v: unknown) => (typeof v === "number" ? v : null);

  return (
    <>
      <PageHeader title={HEADER}>
        A local Gemma model gets the same honest features as the trained models, written as a table row, and returns a
        probability. It is scored on all {count(meta.n_flights)} test flights, the same flights as every other model.
      </PageHeader>

      <ChartCard
        title="ROC-AUC, departs 15+ min late"
        subtitle={`${caption} Lines show 95% intervals that resample whole days. Higher is better; 0.5 is chance.`}
        table={
          <DataTable
            rows={rows}
            columns={[
              { label: "Model", value: (r) => r.label },
              { label: "ROC-AUC", value: (r) => fixed(r.roc_auc), numeric: true },
              { label: "95% CI", value: (r) => ci(r.lo, r.hi), numeric: true },
              { label: "Flights", value: () => count(meta.n_flights), numeric: true },
            ]}
          />
        }
      >
        <ResponsiveContainer width="100%" height={rows.length * 48 + 40}>
          <BarChart data={rows} layout="vertical" margin={{ top: 4, left: 8, right: 24, bottom: 4 }}>
            <CartesianGrid {...gridProps} horizontal={false} vertical />
            <XAxis type="number" domain={axis.domain} ticks={axis.ticks} tickFormatter={axis.format} {...axisProps} />
            <YAxis type="category" dataKey="label" width={narrow ? 110 : 170} {...axisProps} axisLine={false} />
            <Tooltip cursor={{ fill: "var(--wash)" }} content={(props) => <ChartTooltip {...props} formatValue={(v) => fixed(v)} />} />
            <Bar isAnimationActive={false} dataKey="roc_auc" name="ROC-AUC" radius={[0, 4, 4, 0]} maxBarSize={26}>
              {rows.map((r) => <Cell key={r.label} fill={r.color} />)}
              <ErrorBar dataKey="err" direction="x" width={6} stroke="var(--text-primary)" strokeWidth={1.5} isAnimationActive={false} />
              {/* Value at the start of the bar, clear of the interval whiskers at its end. */}
              <LabelList
                dataKey="roc_auc"
                content={({ x, y, height, value }) => (
                  <text x={Number(x) + 8} y={Number(y) + Number(height) / 2} dominantBaseline="central" fill="#fff" fontSize={12} fontWeight={600}>
                    {fixed(Number(value))}
                  </text>
                )}
              />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </ChartCard>

      <Notice>
        Gemma uses one fixed setting (no examples in the prompt, thinking off), informed by an earlier exploratory study on
        a smaller sample. It was not tuned on these test flights. Replies that could not be read fall back to the training
        late rate and stay in the evaluation.
      </Notice>

      {multi.data ? (
        <ChartCard title="Spotting 60+ minute delays" subtitle="Three-class task (on time / 15–59 min / 60+ min late), same flights. ROC-AUC with 95% day-resampled intervals.">
          <DataTable
            rows={multiRows}
            columns={[
              { label: "Model", value: multiLabel },
              { label: "ROC-AUC, 60+", value: (r) => fixed(num(r["roc_auc_60+"])), numeric: true },
              { label: "95% CI", value: (r) => ci(num(r["roc_auc_60+_lo"]), num(r["roc_auc_60+_hi"])), numeric: true },
              { label: "ROC-AUC, 15+", value: (r) => fixed(num(r.roc_auc_late15)), numeric: true },
              { label: "Flights", value: (r) => count(r.n), numeric: true },
            ]}
          />
        </ChartCard>
      ) : (
        <Notice>The 60+ minute comparison is still running on the full set of test flights and will appear here when complete.</Notice>
      )}

      <ChartCard title="Cost and reply quality">
        <DataTable
          rows={gemma}
          columns={[
            { label: "Model", value: (r) => gemmaLabel(r.llm_model) },
            { label: "Flights", value: (r) => count(r.n), numeric: true },
            { label: "Seconds per flight", value: (r) => fixed(r.sec_per_pred, 2), numeric: true },
            { label: "Unreadable replies", value: (r) => percent(r.unparsed ?? 0, 1), numeric: true },
          ]}
        />
      </ChartCard>
    </>
  );
}

// Older sampled or --test runs (local only): ROC-AUC against the number of examples.
function Sampled({ llm }: { llm: Llm }) {
  const data = llm;
  const main = data.summary.filter((r) => !r.model.includes("@"));
  const thinking = data.summary.filter((r) => r.model.includes("@think_subset") && r.llm_model);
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
      <PageHeader title={HEADER}>
        Local Gemma models get the same honest features as the trees, written as CSV rows, plus a few labelled
        example flights from the months before, and return a probability. They are compared on the same flights.
      </PageHeader>

      {data.test_run && (
        <Notice tone="warning">
          These are results from a <strong>test run</strong> ({count(flights)} flights, from{" "}
          <code>{data.source}</code>). With so few flights the intervals span almost everything and the trained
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
