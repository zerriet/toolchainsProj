"use client";

import { type ReactNode, useState } from "react";

export interface LegendItem {
  label: string;
  color: string;
  kind?: "line" | "rect" | "dot";
}

export function Legend({ items }: { items: LegendItem[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs" style={{ color: "var(--text-secondary)" }}>
      {items.map((item) => (
        <li key={item.label} className="flex items-center gap-1.5">
          {item.kind === "rect" ? (
            <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: item.color }} />
          ) : item.kind === "dot" ? (
            <span className="inline-block h-2 w-2 rounded-full" style={{ background: item.color }} />
          ) : (
            <span className="inline-block h-0.5 w-4 rounded" style={{ background: item.color }} />
          )}
          {item.label}
        </li>
      ))}
    </ul>
  );
}

export interface Column<Row> {
  label: string;
  value: (row: Row) => ReactNode;
  numeric?: boolean;
}

export function DataTable<Row>({ columns, rows, scroll = false }: { columns: Column<Row>[]; rows: Row[]; scroll?: boolean }) {
  return (
    <div className={scroll ? "max-h-[28rem] overflow-auto" : "overflow-x-auto"}>
      <table className="w-full text-sm">
        <thead className="sticky top-0" style={{ background: "var(--surface-1)" }}>
          <tr style={{ color: "var(--text-secondary)" }}>
            {columns.map((column) => (
              <th key={column.label} className={`px-2 py-1.5 font-medium ${column.numeric ? "text-right" : "text-left"}`}>
                {column.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map((row, index) => (
            <tr key={index} style={{ borderTop: "1px solid var(--grid)" }}>
              {columns.map((column) => (
                <td key={column.label} className={`px-2 py-1.5 ${column.numeric ? "text-right" : "text-left"}`}>
                  {column.value(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A chart with its title, legend and table-view twin (every chart has one). */
export function ChartCard({
  title,
  subtitle,
  legend,
  table,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  legend?: LegendItem[];
  table?: ReactNode;
  children: ReactNode;
}) {
  const [showTable, setShowTable] = useState(false);
  return (
    <figure
      className="flex flex-col gap-3 rounded-lg p-4"
      style={{ background: "var(--surface-1)", border: "1px solid var(--border)" }}
    >
      <figcaption className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold">{title}</h2>
          {subtitle && (
            <p className="mt-0.5 text-xs" style={{ color: "var(--text-secondary)" }}>
              {subtitle}
            </p>
          )}
        </div>
        {table && (
          <button
            type="button"
            onClick={() => setShowTable(!showTable)}
            className="shrink-0 rounded px-2 py-1 text-xs"
            style={{ border: "1px solid var(--border)", color: "var(--text-secondary)" }}
          >
            {showTable ? "Show chart" : "Show table"}
          </button>
        )}
      </figcaption>
      {legend && legend.length > 1 && !showTable && <Legend items={legend} />}
      {showTable ? table : children}
    </figure>
  );
}
