"use client";

import { useEffect, useState } from "react";

// Files written by scripts/10_export_dashboard.py into public/data/.
export interface Meta {
  generated_utc: string;
  commit: string;
  n_flights: number;
  late_rate: number;
  test_months: [string, string];
  n_months: number;
  models: string[];
  available: Partial<Record<"binary" | "selection" | "pipeline" | "mlp" | "llm" | "llm_multiclass" | "summary_multiclass", boolean>>;
  cohort?: { sha256: string; n_flights: number; test_months: string[] };
  unified?: boolean;
  public?: boolean;
  /** "pending" until full-cohort LLM inference has finished for both tasks. */
  llm_status?: "complete" | "pending";
}

export interface Flights {
  date: string[];
  hour: number[];
  carrier: string[];
  dest: string[];
  inbound: string[];
  first_flight: number[];
  bad_weather: number[];
  y: number[];
  delay: number[];
  p: Record<string, number[]>;
}

export interface SummaryRow {
  model: string;
  n: number;
  pos_rate: number;
  roc_auc: number;
  pr_auc: number;
  brier: number;
  log_loss: number;
  roc_auc_before_9am: number;
  roc_auc_after_9am: number;
  roc_auc_fold_sd: number;
  d_roc_auc_lo: number | null;
  d_roc_auc_hi: number | null;
}

export interface FoldRow {
  test_month: string;
  model: string;
  n: number;
  pos_rate: number;
  roc_auc: number;
  pr_auc: number;
  brier: number;
  log_loss: number;
}

export interface SelectionCandidate {
  model: "hgb" | "lr";
  log_loss: number;
  log_loss_sd: number;
  brier: number;
  months: number;
  learning_rate?: number;
  max_leaf_nodes?: number;
  min_samples_leaf?: number;
  max_iter?: number;
  l2_regularization?: number;
  C?: number;
}

export interface Selection {
  candidates: SelectionCandidate[];
  chosen: { hgb?: Record<string, number>; lr?: Record<string, number> } | null;
}

export interface Pipeline {
  steps: Array<{ step: string; rows: number; note: string }>;
  manifest?: {
    created_utc: string;
    code: { commit: string; uncommitted_source_changes: boolean | null };
    settings: Record<string, string | number | boolean | string[]>;
  };
}

export interface LlmRow {
  model: string;
  n: number;
  roc_auc: number;
  roc_auc_lo: number | null;
  roc_auc_hi: number | null;
  brier: number;
  log_loss: number;
  llm_model: string | null;
  think: string | null;
  k: number | null;
  sec_per_pred: number | null;
  unparsed: number | null;
  d_roc_auc_vs_hgb_lo?: number | null;
  d_roc_auc_vs_hgb_hi?: number | null;
}

/** Multiclass LLM summary rows: ROC-AUC for 60+ and 15+ min late, with day-bootstrap CIs. */
export type LlmMulticlassRow = Pick<LlmRow, "model" | "n" | "llm_model" | "think" | "k"> & Record<string, number | string | null>;

export interface Llm<Row = LlmRow> {
  source: string;
  test_run: boolean;
  summary: Row[];
  config: Record<string, unknown> & { all_test_flights?: boolean };
  cohort?: { sha256: string; n_flights: number };
}

/** One-filter slices pre-computed by 10_export_dashboard.py --public (the hosted site). */
export interface ExploreSlice {
  dimension: "all" | "month" | "carrier" | "hour" | "inbound" | "weather" | "first_flight";
  value: string;
  n: number;
  late: number;
  metrics?: Record<string, { roc_auc: number | null; pr_auc: number | null; brier: number; log_loss: number }>;
  roc?: Record<string, Array<[number, number]>>;
  calibration?: Record<string, Array<[number, number, number]>>;
}

export interface ExploreSlices {
  min_flights: number;
  min_late: number;
  total: number;
  models: string[];
  carriers: Record<string, number>;
  slices: ExploreSlice[];
}

// Set at build time by `npm run build:public`; inlined into the bundle.
export const PUBLIC_SITE = process.env.NEXT_PUBLIC_SITE_MODE === "public";

const BASE = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
const cache = new Map<string, Promise<unknown>>();

function load<T>(name: string): Promise<T> {
  if (!cache.has(name)) {
    cache.set(
      name,
      fetch(`${BASE}/data/${name}`).then((response) => {
        if (!response.ok) throw new Error(`${name} not found (HTTP ${response.status})`);
        return response.json();
      }),
    );
  }
  return cache.get(name) as Promise<T>;
}

export interface Loaded<T> {
  data: T | null;
  error: string | null;
}

/** Load one exported JSON file; the result is cached for the whole session. */
export function useData<T>(name: string, enabled = true): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>({ data: null, error: null });
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    load<T>(name)
      .then((data) => live && setState({ data, error: null }))
      .catch((error: Error) => live && setState({ data: null, error: error.message }));
    return () => {
      live = false;
    };
  }, [name, enabled]);
  return state;
}
