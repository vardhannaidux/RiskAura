import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { useToken } from "@/lib/api";
import type { AlertEvent, DecisionEvent } from "@/lib/types";
import { backendWsUrl } from "@/lib/config";

/** "/ws" (same host, behind a proxy) or a full ws:// / wss:// URL. */
export function resolveWsUrl(url: string, loc: { protocol: string; host: string } = window.location): string {
  if (!url.startsWith("/")) return url;
  return `${loc.protocol === "https:" ? "wss" : "ws"}://${loc.host}${url}`;
}

export const WS_URL =
  backendWsUrl() ?? resolveWsUrl((import.meta.env.VITE_WS_URL as string | undefined) ?? "ws://localhost:8005/ws");
export const TOPICS = ["txn.decision", "alerts"] as const;
export type Topic = (typeof TOPICS)[number];
export type LiveStatus = "no-token" | "connecting" | "open" | "closed";

export interface LabelEvent {
  txn_id: string;
  case_id: string;
  analyst_id: string;
  labelled_at: number;
  is_fraud: boolean;
  fraud_type?: string | null;
}

export type LiveMessage =
  | { topic: "txn.decision"; data: DecisionEvent }
  | { topic: "alerts"; data: AlertEvent }
  | { topic: "labels"; data: LabelEvent }
  | { topic: "heartbeat"; data: { ts: number } };

const DECISIONS = new Set(["APPROVE", "REVIEW", "DECLINE"]);

/** Parse one realtime-service frame ({"topic": ..., "data": ...}); null for anything malformed. */
export function parseMessage(raw: string): LiveMessage | null {
  try {
    const m = JSON.parse(raw);
    if (!m || typeof m !== "object" || typeof m.data !== "object" || m.data === null) return null;
    const d = m.data;
    if (m.topic === "txn.decision" && typeof d.txn_id === "string") {
      // validate what the UI relies on; tolerate missing optional fields
      if (d.decision !== undefined && !DECISIONS.has(d.decision)) return null;
      if (d.risk_score !== undefined && typeof d.risk_score !== "number") return null;
      return m as LiveMessage;
    }
    if (m.topic === "alerts" && typeof d.alert_id === "string") return m as LiveMessage;
    if (m.topic === "labels" && typeof d.case_id === "string" && typeof d.txn_id === "string") return m as LiveMessage;
    if (m.topic === "heartbeat" && typeof d.ts === "number") return m as LiveMessage;
    return null;
  } catch {
    return null;
  }
}

export function feedUrl(token: string, topics: readonly string[] = TOPICS, base = WS_URL): string {
  return `${base}?token=${encodeURIComponent(token)}&topics=${topics.map(encodeURIComponent).join(",")}`;
}

/** Exponential backoff 1s, 2s, 4s ... capped at 30s. */
export function backoffMs(attempt: number): number {
  return Math.min(30_000, 1000 * 2 ** Math.max(0, attempt));
}

/** Newest first, de-duplicated by key, capped at max. */
export function pushCapped<T>(list: T[], item: T, key: (t: T) => string, max: number): T[] {
  const k = key(item);
  return [item, ...list.filter((x) => key(x) !== k)].slice(0, max);
}

export interface LiveFeed {
  status: LiveStatus;
  decisions: DecisionEvent[];
  alerts: AlertEvent[];
}

/** One shared connection for the whole app (provided by LiveProvider); pages read it with useLiveFeed. */
export const LiveFeedContext = createContext<LiveFeed | null>(null);

/**
 * The live feed. Inside LiveProvider this is the app-wide connection; outside it (or with an explicit
 * token) the hook opens its own WebSocket.
 */
export function useLiveFeed(max = 200, tokenOverride?: string | null): LiveFeed {
  const shared = useContext(LiveFeedContext);
  const useShared = shared !== null && tokenOverride === undefined;
  const own = useLiveConnection(max, tokenOverride, !useShared);
  return useShared ? shared : own;
}

export function useLiveStatus(): LiveStatus {
  return useLiveFeed().status;
}

/** Subscribe to the realtime service; reconnects with backoff while mounted. */
export function useLiveConnection(max = 200, tokenOverride?: string | null, enabled = true): LiveFeed {
  const stored = useToken();
  const token = enabled ? (tokenOverride === undefined ? stored : tokenOverride) : null;
  const [status, setStatus] = useState<LiveStatus>(token ? "connecting" : "no-token");
  const [decisions, setDecisions] = useState<DecisionEvent[]>([]);
  const [alerts, setAlerts] = useState<AlertEvent[]>([]);

  useEffect(() => {
    if (!token) {
      setStatus("no-token");
      return;
    }
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;
    let stopped = false;

    const connect = () => {
      setStatus("connecting");
      ws = new WebSocket(feedUrl(token));
      ws.onopen = () => {
        attempt = 0;
        setStatus("open");
      };
      ws.onmessage = (ev) => {
        const m = parseMessage(String(ev.data));
        if (!m) return;
        if (m.topic === "txn.decision") setDecisions((l) => pushCapped(l, m.data, (d) => d.txn_id, max));
        else if (m.topic === "alerts") setAlerts((l) => pushCapped(l, m.data, (a) => a.alert_id, max));
      };
      ws.onclose = () => {
        setStatus("closed");
        if (!stopped) timer = setTimeout(connect, backoffMs(attempt++));
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [token, max]);

  return { status, decisions, alerts };
}

export interface Kpis {
  perMinute: number;
  declined: number;
  inReview: number;
  p99LatencyMs: number | null;
}

/** Control-room numbers over the decisions received so far (perMinute over the last 60 s). */
export function kpis(decisions: DecisionEvent[], now = Date.now()): Kpis {
  const lat = decisions.map((d) => d.latency_ms).filter(Number.isFinite).sort((a, b) => a - b);
  return {
    perMinute: decisions.filter((d) => now - d.decided_at <= 60_000).length,
    declined: decisions.filter((d) => d.decision === "DECLINE").length,
    inReview: decisions.filter((d) => d.decision === "REVIEW").length,
    p99LatencyMs: lat.length ? lat[Math.min(lat.length - 1, Math.ceil(0.99 * lat.length) - 1)] : null,
  };
}

export function useKpis(decisions: DecisionEvent[]): Kpis {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(t);
  }, []);
  return useMemo(() => kpis(decisions, now), [decisions, now]);
}
