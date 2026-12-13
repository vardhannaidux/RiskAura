import { create } from "zustand";
import type { LabelEvent, LiveStatus } from "@/lib/live";
import type { AlertEvent, DecisionEvent } from "@/lib/types";

// Live feed state: Kafka -> realtime service -> WebSocket -> RealtimeClient -> (batched) this store ->
// components. Bounded lists, newest first, de-duplicated by id.

export const LIMITS = { decisions: 1000, alerts: 200, labels: 200 } as const;

export interface LiveTotals {
  decisions: number;
  approve: number;
  review: number;
  decline: number;
  degraded: number;
}

interface LiveState {
  status: LiveStatus;
  lastMessageAt: number | null;
  connectedAt: number | null;
  reconnects: number;
  decisions: DecisionEvent[];
  alerts: AlertEvent[];
  labels: LabelEvent[];
  totals: LiveTotals;          // counted since this page loaded (not capped)
  unreadAlerts: number;
  setStatus: (s: LiveStatus) => void;
  ingest: (batch: { decisions: DecisionEvent[]; alerts: AlertEvent[]; labels: LabelEvent[] }, at: number) => void;
  markAlertsRead: () => void;
  reset: () => void;
}

const EMPTY_TOTALS: LiveTotals = { decisions: 0, approve: 0, review: 0, decline: 0, degraded: 0 };

/** Prepend `incoming` (oldest..newest) to `list` (newest first), skipping ids already present, capped. */
export function mergeNewestFirst<T>(list: T[], incoming: T[], key: (t: T) => string, max: number): { list: T[]; added: T[] } {
  if (!incoming.length) return { list, added: [] };
  const seen = new Set(list.map(key));
  const added: T[] = [];
  for (const item of incoming) {
    const k = key(item);
    if (seen.has(k)) continue;
    seen.add(k);
    added.push(item);
  }
  return { list: [...added].reverse().concat(list).slice(0, max), added };
}

export const useLiveStore = create<LiveState>((set) => ({
  status: "no-token",
  lastMessageAt: null,
  connectedAt: null,
  reconnects: 0,
  decisions: [],
  alerts: [],
  labels: [],
  totals: EMPTY_TOTALS,
  unreadAlerts: 0,
  setStatus: (status) =>
    set((s) => ({
      status,
      connectedAt: status === "open" ? Date.now() : s.connectedAt,
      reconnects: status === "open" && s.connectedAt !== null ? s.reconnects + 1 : s.reconnects,
    })),
  ingest: (batch, at) =>
    set((s) => {
      const d = mergeNewestFirst(s.decisions, batch.decisions, (x) => x.txn_id, LIMITS.decisions);
      const a = mergeNewestFirst(s.alerts, batch.alerts, (x) => x.alert_id, LIMITS.alerts);
      const l = mergeNewestFirst(s.labels, batch.labels, (x) => `${x.case_id}:${x.labelled_at}`, LIMITS.labels);
      const t = { ...s.totals };
      for (const x of d.added) {
        t.decisions += 1;
        if (x.decision === "APPROVE") t.approve += 1;
        else if (x.decision === "REVIEW") t.review += 1;
        else if (x.decision === "DECLINE") t.decline += 1;
        if (x.degraded) t.degraded += 1;
      }
      return { decisions: d.list, alerts: a.list, labels: l.list, totals: t, lastMessageAt: at,
               unreadAlerts: s.unreadAlerts + a.added.length };
    }),
  markAlertsRead: () => set({ unreadAlerts: 0 }),
  reset: () => set({ decisions: [], alerts: [], labels: [], totals: EMPTY_TOTALS, unreadAlerts: 0 }),
}));
