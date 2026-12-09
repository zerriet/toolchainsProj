"use client";

import type { ReactNode } from "react";

/** Stat tile: label, value (proportional figures), optional delta and hint. */
export function StatTile({
  label,
  value,
  delta,
  hint,
}: {
  label: string;
  value: ReactNode;
  delta?: { text: string; good: boolean } | null;
  hint?: ReactNode;
}) {
  return (
    <div className="rounded-lg p-4" style={{ background: "var(--surface-1)", border: "1px solid var(--border)" }}>
      <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
        {label}
      </div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {delta && (
        <div className="mt-0.5 text-xs font-medium" style={{ color: delta.good ? "var(--success-text)" : "var(--critical)" }}>
          {delta.good ? "▲" : "▼"} {delta.text}
        </div>
      )}
      {hint && (
        <div className="mt-1 text-xs" style={{ color: "var(--muted)" }}>
          {hint}
        </div>
      )}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warning"; children: ReactNode }) {
  return (
    <div
      className="rounded-lg px-4 py-3 text-sm"
      style={{
        background: "var(--wash)",
        border: `1px solid ${tone === "warning" ? "var(--warning)" : "var(--border)"}`,
        color: "var(--text-primary)",
      }}
    >
      {tone === "warning" && <span aria-hidden>⚠ </span>}
      {children}
    </div>
  );
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="flex flex-col gap-1">
      <h1 className="text-xl font-semibold">{title}</h1>
      {children && (
        <p className="max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>
          {children}
        </p>
      )}
    </header>
  );
}

/** Shown while a file loads, or when it is missing (with the command that creates it). */
export function Status({ error, what = "results" }: { error: string | null; what?: string }) {
  if (!error) {
    return <p className="text-sm" style={{ color: "var(--muted)" }}>Loading {what}…</p>;
  }
  return (
    <Notice tone="warning">
      Could not load {what}: {error}. From the repository root, run{" "}
      <code className="rounded px-1" style={{ background: "var(--wash)" }}>
        uv run python scripts/10_export_dashboard.py
      </code>{" "}
      (after <code>04_select.py</code> and <code>05_evaluate.py</code>), then reload.
    </Notice>
  );
}

export function Select<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: Array<{ value: T; label: string }>;
  onChange: (value: T) => void;
}) {
  return (
    <label className="flex flex-col gap-1 text-xs" style={{ color: "var(--text-secondary)" }}>
      {label}
      <select
        value={value}
        onChange={(event) => onChange(event.target.value as T)}
        className="rounded-md px-2 py-1.5 text-sm"
        style={{ background: "var(--surface-1)", border: "1px solid var(--border)", color: "var(--text-primary)" }}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}
