import type { DecisionEvent } from "@/lib/types";

export interface Bucket {
  t: number;          // bucket start (ms)
  total: number;
  review: number;
  decline: number;
}

/** Decisions per time bucket over the last `span` ms (oldest first), for sparklines and the mix chart. */
export function buckets(decisions: DecisionEvent[], now = Date.now(), span = 5 * 60_000, size = 15_000): Bucket[] {
  const n = Math.ceil(span / size);
  const start = now - n * size;
  const out: Bucket[] = Array.from({ length: n }, (_, i) => ({ t: start + i * size, total: 0, review: 0, decline: 0 }));
  for (const d of decisions) {
    const i = Math.floor((d.decided_at - start) / size);
    if (i < 0 || i >= n) continue;
    out[i].total += 1;
    if (d.decision === "REVIEW") out[i].review += 1;
    if (d.decision === "DECLINE") out[i].decline += 1;
  }
  return out;
}

/** Share of each decision type (0..1) among the given decisions. */
export function decisionMix(decisions: DecisionEvent[]): Record<"APPROVE" | "REVIEW" | "DECLINE", number> {
  const n = decisions.length || 1;
  const c = { APPROVE: 0, REVIEW: 0, DECLINE: 0 };
  for (const d of decisions) c[d.decision] += 1;
  return { APPROVE: c.APPROVE / n, REVIEW: c.REVIEW / n, DECLINE: c.DECLINE / n };
}
