"use client";

// Tooltip content: the value leads (strong), the series name follows, keyed by
// a short line in the series colour. Labels are rendered as text, never HTML.

interface Entry {
  name?: unknown;
  value?: unknown;
  color?: string;
  stroke?: string;
  fill?: string;
}

export function ChartTooltip({
  active,
  payload,
  label,
  formatLabel,
  formatValue,
}: {
  active?: boolean;
  payload?: readonly Entry[];
  label?: string | number;
  formatLabel?: (label: string | number) => string;
  formatValue?: (value: number) => string;
}) {
  if (!active || !payload?.length) return null;
  const format = formatValue ?? ((value: number) => value.toFixed(3));
  return (
    <div
      className="rounded-md px-3 py-2 text-xs shadow-sm"
      style={{ background: "var(--surface-1)", border: "1px solid var(--border)", color: "var(--text-primary)" }}
    >
      {label !== undefined && (
        <div className="mb-1" style={{ color: "var(--text-secondary)" }}>
          {formatLabel ? formatLabel(label) : String(label)}
        </div>
      )}
      <ul className="flex flex-col gap-0.5">
        {payload.map((entry, index) => {
          const value = typeof entry.value === "number" ? format(entry.value) : String(entry.value ?? "—");
          return (
            <li key={`${entry.name}-${index}`} className="flex items-center gap-2">
              <span className="inline-block h-0.5 w-3 rounded" style={{ background: entry.stroke ?? entry.color ?? entry.fill }} />
              <span className="tabular font-semibold">{value}</span>
              <span style={{ color: "var(--text-secondary)" }}>{String(entry.name ?? "")}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export const axisProps = {
  stroke: "var(--axis)",
  tickLine: false,
  tick: { fill: "var(--muted)", fontSize: 12 },
} as const;

export const gridProps = { stroke: "var(--grid)", vertical: false } as const;
