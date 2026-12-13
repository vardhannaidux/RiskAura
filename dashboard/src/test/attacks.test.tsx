import { describe, expect, it, vi } from "vitest";
import { progress as attackProgress } from "@/features/attacks/AttackLabPage";
import { apiFetch, ApiError, getToken, setToken } from "@/lib/api";
import { label, launchAttack } from "@/lib/attacks";

function mockFetch(handler: (url: string, init: RequestInit) => [number, unknown]) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init = {}) => {
    const [status, body] = handler(String(input), init);
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
}

describe("api client", () => {
  it("sends the stored JWT as a bearer token", async () => {
    setToken("abc");
    const f = mockFetch(() => [200, { ok: true }]);
    await apiFetch("http://x", "/y");
    expect(new Headers(f.mock.calls[0][1]?.headers).get("Authorization")).toBe("Bearer abc");
  });

  it("raises ApiError with the server detail and drops the token on 401", async () => {
    setToken("old");
    mockFetch(() => [401, { detail: "token expired" }]);
    await expect(apiFetch("http://x", "/y")).rejects.toMatchObject({ status: 401, message: "token expired" });
    expect(getToken()).toBeNull();
  });
});

describe("attacks", () => {
  it("posts to /v1/attacks/{scenario} with a clamped count", async () => {
    const f = mockFetch(() => [200, { scenario: "velocity_burst", incidents: 20, transactions: 5, txn_ids: [], launched_by: "a" }]);
    await launchAttack("velocity_burst", 999);
    expect(f.mock.calls[0][0]).toBe("http://localhost:8006/v1/attacks/velocity_burst?count=20");
    expect(f.mock.calls[0][1]?.method).toBe("POST");
  });

  it("labels scenarios for humans", () => {
    expect(label("mule_ring_layering")).toBe("Mule ring layering");
  });

  it("ApiError keeps the status", () => {
    expect(new ApiError(403, "no").status).toBe(403);
  });
});

describe("attackProgress", () => {
  it("counts scored and flagged transactions of one launch only", () => {
    const dec = (txn_id: string, decision: "APPROVE" | "REVIEW" | "DECLINE") => ({
      txn_id, payer_id: "U1", decided_at: 1, decision, risk_score: 0.5, layer_scores: {}, reason_codes: [],
      model_version: "m", latency_ms: 5,
    });
    const p = attackProgress(
      { scenario: "velocity_burst", incidents: 1, transactions: 3, txn_ids: ["A", "B", "C"], launched_by: "a" },
      [dec("A", "DECLINE"), dec("B", "APPROVE"), dec("Z", "DECLINE")],
    );
    expect(p).toMatchObject({ sent: 3, scored: 2, caught: 1, declined: 1 });
  });
});
