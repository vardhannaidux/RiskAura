import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RealtimeClient } from "@/services/realtime";
import { mergeNewestFirst, useLiveStore } from "@/store/live";

class FakeWS {
  static all: FakeWS[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) { FakeWS.all.push(this); }
  close() { this.closed = true; this.onclose?.(); }
  send(topic: string, data: object) { this.onmessage?.({ data: JSON.stringify({ topic, data }) }); }
}

const dec = (id: string, decision = "APPROVE") => ({
  txn_id: id, payer_id: "U1", decided_at: 1, decision, risk_score: 0.2, layer_scores: {}, reason_codes: [],
  model_version: "m", latency_ms: 5,
});

describe("RealtimeClient", () => {
  beforeEach(() => { vi.useFakeTimers(); FakeWS.all = []; });
  afterEach(() => vi.useRealTimers());

  function make() {
    const statuses: string[] = [];
    const batches: { decisions: unknown[]; alerts: unknown[] }[] = [];
    const c = new RealtimeClient({
      socket: (u) => new FakeWS(u) as unknown as WebSocket, flushMs: 250, silenceMs: 45_000,
      onStatus: (s) => statuses.push(s), onBatch: (b) => batches.push(b),
    });
    return { c, statuses, batches };
  }

  it("batches a burst of events into one update and ignores heartbeats and junk", () => {
    const { c, batches } = make();
    c.start("tok");
    const ws = FakeWS.all[0];
    expect(ws.url).toContain("token=tok");
    ws.onopen?.();
    for (let i = 0; i < 50; i++) ws.send("txn.decision", dec(`T${i}`));
    ws.send("heartbeat", { ts: 1 });
    ws.onmessage?.({ data: "{broken" });
    expect(batches).toHaveLength(0);
    vi.advanceTimersByTime(250);
    expect(batches).toHaveLength(1);
    expect(batches[0].decisions).toHaveLength(50);
    c.stop();
  });

  it("reconnects with backoff after a drop", () => {
    const { c, statuses } = make();
    c.start("tok");
    FakeWS.all[0].onopen?.();
    FakeWS.all[0].close();
    expect(statuses.at(-1)).toBe("closed");
    vi.advanceTimersByTime(1300);
    expect(FakeWS.all).toHaveLength(2);
    c.stop();
  });

  it("treats 45 s of silence (no heartbeat either) as a dead link", () => {
    const { c } = make();
    c.start("tok");
    FakeWS.all[0].onopen?.();
    vi.advanceTimersByTime(44_000);
    FakeWS.all[0].send("heartbeat", { ts: 2 });     // a heartbeat keeps it alive
    vi.advanceTimersByTime(44_000);
    expect(FakeWS.all).toHaveLength(1);
    vi.advanceTimersByTime(2_000 + 1_500);          // silence -> closed -> reconnect
    expect(FakeWS.all.length).toBeGreaterThan(1);
    expect(FakeWS.all[0].closed).toBe(true);
    c.stop();
  });
});

describe("live store", () => {
  it("merges newest first, skips duplicates and caps", () => {
    const { list, added } = mergeNewestFirst([{ id: "b" }, { id: "a" }], [{ id: "b" }, { id: "c" }, { id: "d" }], (x) => x.id, 3);
    expect(list.map((x) => x.id)).toEqual(["d", "c", "b"]);
    expect(added.map((x) => x.id)).toEqual(["c", "d"]);
  });

  it("counts totals only for new decisions and tracks unread alerts", () => {
    const s = useLiveStore.getState();
    s.reset();
    s.ingest({ decisions: [dec("A", "DECLINE"), dec("B", "REVIEW")] as never, alerts: [{ alert_id: "X" }] as never, labels: [] }, 1);
    s.ingest({ decisions: [dec("A", "DECLINE")] as never, alerts: [], labels: [] }, 2);
    const t = useLiveStore.getState();
    expect(t.totals).toMatchObject({ decisions: 2, decline: 1, review: 1 });
    expect(t.unreadAlerts).toBe(1);
    t.markAlertsRead();
    expect(useLiveStore.getState().unreadAlerts).toBe(0);
  });
});
