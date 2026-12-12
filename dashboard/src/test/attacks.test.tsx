import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AttackLauncher } from "@/components/AttackLauncher";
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

  it("asks for sign-in when there is no token", () => {
    render(<AttackLauncher />);
    expect(screen.getByRole("form", { name: /sign in/i })).toBeInTheDocument();
  });

  it("lists scenarios from the API and reports a launch", async () => {
    setToken("t");
    mockFetch((_url, init) =>
      init.method === "POST"
        ? [200, { scenario: "account_takeover", incidents: 1, transactions: 7, txn_ids: [], launched_by: "a" }]
        : [200, ["account_takeover", "velocity_burst"]],
    );
    render(<AttackLauncher />);
    const btn = await screen.findByRole("button", { name: "Account takeover" });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Refund abuse" })).toBeNull());
    fireEvent.click(btn);
    expect(await screen.findByRole("status")).toHaveTextContent("7 transactions");
  });

  it("shows the API error and falls back to known scenarios when offline", async () => {
    setToken("t");
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    render(<AttackLauncher />);
    expect(await screen.findByText(/not reachable/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Velocity burst" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Failed to fetch");
  });

  it("ApiError keeps the status", () => {
    expect(new ApiError(403, "no").status).toBe(403);
  });
});

describe("attackProgress", () => {
  it("counts scored and flagged transactions of one launch only", async () => {
    const { attackProgress } = await import("@/components/AttackTracker");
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
