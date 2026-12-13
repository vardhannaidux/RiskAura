import { act, render, renderHook, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { backoffMs, feedUrl, kpis, parseMessage, pushCapped, resolveWsUrl, useLiveFeed } from "@/lib/live";
import { MemoryRouter } from "react-router-dom";
import { TransactionsTable } from "@/pages/Transactions";
import type { DecisionEvent } from "@/lib/types";

const dec = (id: string, over: Partial<DecisionEvent> = {}): DecisionEvent => ({
  txn_id: id, payer_id: "U1", decided_at: 1_000_000, decision: "APPROVE", risk_score: 0.1,
  layer_scores: {}, reason_codes: [], model_version: "v1", latency_ms: 10, ...over,
});

class FakeWS {
  static last: FakeWS | null = null;
  onopen?: () => void;
  onmessage?: (e: { data: string }) => void;
  onclose?: () => void;
  closed = false;
  constructor(public url: string) {
    FakeWS.last = this;
  }
  close() {
    this.closed = true;
  }
}

describe("live helpers", () => {
  it("parses decision and alert frames and rejects junk", () => {
    expect(parseMessage(JSON.stringify({ topic: "txn.decision", data: dec("T1") }))?.topic).toBe("txn.decision");
    expect(parseMessage(JSON.stringify({ topic: "alerts", data: { alert_id: "A1" } }))?.topic).toBe("alerts");
    expect(parseMessage("not json")).toBeNull();
    expect(parseMessage(JSON.stringify({ topic: "txn.decision", data: {} }))).toBeNull();
    expect(parseMessage(JSON.stringify({ topic: "other", data: { txn_id: "x" } }))).toBeNull();
  });

  it("builds the ws url with an encoded token", () => {
    expect(feedUrl("a b", ["alerts"], "ws://h/ws")).toBe("ws://h/ws?token=a%20b&topics=alerts");
  });

  it("backs off exponentially up to 30 s", () => {
    expect([0, 1, 2, 10].map(backoffMs)).toEqual([1000, 2000, 4000, 30_000]);
  });

  it("keeps newest first, de-duplicated and capped", () => {
    let l: string[] = [];
    for (const x of ["a", "b", "a", "c"]) l = pushCapped(l, x, (s) => s, 2);
    expect(l).toEqual(["c", "a"]);
  });

  it("computes control-room KPIs", () => {
    const now = 2_000_000;
    const ds = [
      dec("1", { decided_at: now - 1000, decision: "DECLINE", latency_ms: 50 }),
      dec("2", { decided_at: now - 120_000, decision: "REVIEW", latency_ms: 20 }),
      dec("3", { decided_at: now - 10, latency_ms: 5 }),
    ];
    expect(kpis(ds, now)).toEqual({ perMinute: 2, declined: 1, inReview: 1, p99LatencyMs: 50 });
    expect(kpis([], now).p99LatencyMs).toBeNull();
  });
});

describe("useLiveFeed", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("WebSocket", FakeWS);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("reports no-token without connecting", () => {
    FakeWS.last = null;
    const { result } = renderHook(() => useLiveFeed(10, null));
    expect(result.current.status).toBe("no-token");
    expect(FakeWS.last).toBeNull();
  });

  it("collects decisions and reconnects after a drop", () => {
    const { result, unmount } = renderHook(() => useLiveFeed(10, "tok"));
    const first = FakeWS.last!;
    expect(first.url).toContain("token=tok");
    act(() => first.onopen?.());
    expect(result.current.status).toBe("open");
    act(() => first.onmessage?.({ data: JSON.stringify({ topic: "txn.decision", data: dec("T9") }) }));
    expect(result.current.decisions.map((d) => d.txn_id)).toEqual(["T9"]);
    act(() => first.onclose?.());
    expect(result.current.status).toBe("closed");
    act(() => vi.advanceTimersByTime(1000));
    expect(FakeWS.last).not.toBe(first);
    unmount();
    expect(FakeWS.last!.closed).toBe(true);
  });
});

describe("TransactionsTable", () => {
  it("renders live decisions", () => {
    render(<MemoryRouter><TransactionsTable feed={{ status: "open", alerts: [], decisions: [dec("T5", { decision: "DECLINE", degraded: true })] }} /></MemoryRouter>);
    expect(screen.getByText("T5")).toBeInTheDocument();
    expect(screen.getByText(/DECLINE \(rules only\)/)).toBeInTheDocument();
  });

  it("shows a waiting message with no data", () => {
    render(<MemoryRouter><TransactionsTable feed={{ status: "open", alerts: [], decisions: [] }} /></MemoryRouter>);
    expect(screen.getByText(/Waiting for decisions/)).toBeInTheDocument();
  });
});

describe("resolveWsUrl", () => {
  it("turns a relative path into ws/wss on the page's host", () => {
    expect(resolveWsUrl("/ws", { protocol: "https:", host: "x.hf.space" })).toBe("wss://x.hf.space/ws");
    expect(resolveWsUrl("/ws", { protocol: "http:", host: "localhost:7860" })).toBe("ws://localhost:7860/ws");
    expect(resolveWsUrl("ws://a:1/ws")).toBe("ws://a:1/ws");
  });
});

describe("runtime config", () => {
  it("derives every service URL from one backend origin", async () => {
    const { backendUrl, backendWsUrl } = await import("@/lib/config");
    const cfg = { backend: "https://abc.trycloudflare.com/" };
    expect(backendUrl("/api/gateway", cfg)).toBe("https://abc.trycloudflare.com/api/gateway");
    expect(backendWsUrl(cfg)).toBe("wss://abc.trycloudflare.com/ws");
    expect(backendUrl("/api/case", {})).toBeUndefined();
  });

  it("ignores a config whose backend is not a bare origin", async () => {
    const { loadRuntimeConfig } = await import("@/lib/config");
    const fake = (async () => new Response(JSON.stringify({ backend: "javascript:alert(1)" }))) as unknown as typeof fetch;
    expect(await loadRuntimeConfig(fake)).toEqual({});
  });
});
