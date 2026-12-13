import { backoffMs, feedUrl, type LabelEvent, type LiveStatus, parseMessage } from "@/lib/live";
import type { AlertEvent, DecisionEvent } from "@/lib/types";

// Framework-free WebSocket client for the realtime service (/ws):
// - exponential backoff with jitter on every drop,
// - watchdog: the server sends a heartbeat after 20 s idle, so 45 s of silence means a dead link -> reconnect,
// - messages are validated, then batched and flushed at most every `flushMs` (one store update per batch,
//   not per event, so a burst of decisions does not re-render the dashboard hundreds of times).

export interface Batch {
  decisions: DecisionEvent[];
  alerts: AlertEvent[];
  labels: LabelEvent[];
}

export interface RealtimeOptions {
  url?: (token: string) => string;
  flushMs?: number;
  silenceMs?: number;
  socket?: (url: string) => WebSocket;
  onStatus: (s: LiveStatus) => void;
  onBatch: (b: Batch, at: number) => void;
}

export class RealtimeClient {
  private ws: WebSocket | null = null;
  private attempt = 0;
  private stopped = true;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;
  private flushTimer: ReturnType<typeof setTimeout> | undefined;
  private watchdog: ReturnType<typeof setTimeout> | undefined;
  private pending: Batch = { decisions: [], alerts: [], labels: [] };
  private readonly o: Required<RealtimeOptions>;

  constructor(opts: RealtimeOptions) {
    this.o = {
      url: (t) => feedUrl(t, ["txn.decision", "alerts", "labels"]),
      flushMs: 250,
      silenceMs: 45_000,
      socket: (u) => new WebSocket(u),
      ...opts,
    };
  }

  start(token: string): void {
    this.stop();
    this.stopped = false;
    this.attempt = 0;
    this.connect(token);
  }

  stop(): void {
    this.stopped = true;
    clearTimeout(this.retryTimer);
    clearTimeout(this.watchdog);
    this.flush();
    const ws = this.ws;
    this.ws = null;
    if (ws) {
      ws.onclose = null;
      ws.close();
    }
  }

  private connect(token: string): void {
    if (this.stopped) return;
    this.o.onStatus("connecting");
    const ws = this.o.socket(this.o.url(token));
    this.ws = ws;
    ws.onopen = () => {
      this.attempt = 0;
      this.o.onStatus("open");
      this.arm(token);
    };
    ws.onmessage = (ev) => {
      this.arm(token);
      const m = parseMessage(String(ev.data));
      if (!m || m.topic === "heartbeat") return;
      if (m.topic === "txn.decision") this.pending.decisions.push(m.data);
      else if (m.topic === "alerts") this.pending.alerts.push(m.data);
      else this.pending.labels.push(m.data);
      if (this.flushTimer === undefined) this.flushTimer = setTimeout(() => this.flush(), this.o.flushMs);
    };
    ws.onclose = () => {
      clearTimeout(this.watchdog);
      this.flush();
      if (this.stopped) return;
      this.o.onStatus("closed");
      const wait = backoffMs(this.attempt++) * (0.8 + Math.random() * 0.4);   // jitter avoids reconnect storms
      this.retryTimer = setTimeout(() => this.connect(token), wait);
    };
    ws.onerror = () => ws.close();
  }

  /** Restart the silence watchdog; if nothing (not even a heartbeat) arrives in time, force a reconnect. */
  private arm(token: string): void {
    clearTimeout(this.watchdog);
    this.watchdog = setTimeout(() => {
      if (this.ws && !this.stopped) {
        const dead = this.ws;
        this.ws = null;
        dead.onclose = null;
        dead.close();
        this.o.onStatus("closed");
        this.retryTimer = setTimeout(() => this.connect(token), backoffMs(this.attempt++));
      }
    }, this.o.silenceMs);
  }

  private flush(): void {
    clearTimeout(this.flushTimer);
    this.flushTimer = undefined;
    const b = this.pending;
    if (!b.decisions.length && !b.alerts.length && !b.labels.length) return;
    this.pending = { decisions: [], alerts: [], labels: [] };
    this.o.onBatch(b, Date.now());
  }
}
