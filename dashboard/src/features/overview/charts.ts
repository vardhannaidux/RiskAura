import type { DecisionEvent } from "@/lib/types";

export interface MixBucket {
  t: number;
  approve: number;
  review: number;
  decline: number;
}

/** Decisions per bucket by type over the last `span` ms (oldest first) for the stacked time-series. */
export function mixSeries(decisions: DecisionEvent[], now = Date.now(), span = 15 * 60_000, size = 30_000): MixBucket[] {
  const n = Math.ceil(span / size);
  const start = now - n * size;
  const out = Array.from({ length: n }, (_, i) => ({ t: start + i * size, approve: 0, review: 0, decline: 0 }));
  for (const d of decisions) {
    const i = Math.floor((d.decided_at - start) / size);
    if (i < 0 || i >= n) continue;
    if (d.decision === "APPROVE") out[i].approve += 1;
    else if (d.decision === "REVIEW") out[i].review += 1;
    else if (d.decision === "DECLINE") out[i].decline += 1;
  }
  return out;
}

/** Histogram of risk scores in 20 bins of 0.05. */
export function riskHistogram(decisions: DecisionEvent[]): number[] {
  const bins = new Array(20).fill(0);
  for (const d of decisions) {
    if (!Number.isFinite(d.risk_score)) continue;
    bins[Math.min(19, Math.max(0, Math.floor(d.risk_score * 20)))] += 1;
  }
  return bins;
}

export function percentile(values: number[], p: number): number | null {
  const v = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (!v.length) return null;
  return v[Math.min(v.length - 1, Math.max(0, Math.ceil(p * v.length) - 1))];
}
