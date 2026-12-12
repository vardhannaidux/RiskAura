import { MemoryRouter } from "react-router-dom";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { setToken } from "@/lib/api";
import Cases from "@/pages/Cases";
import type { CaseRow } from "@/lib/types";

const row = (over: Partial<CaseRow> = {}): CaseRow => ({
  case_id: "C-T1", txn_id: "T1", payer_id: "U1", risk_score: 0.42, decision: "REVIEW",
  reason_codes: ["9 payments in the last 1 minute"], priority: 0.9, status: "OPEN",
  assigned_to: null, created_at: 1, resolved_at: null, notes: null, ...over,
});

describe("Cases page", () => {
  it("asks for sign-in without a token", () => {
    render(<MemoryRouter><Cases /></MemoryRouter>);
    expect(screen.getByRole("form", { name: "Sign in" })).toBeInTheDocument();
  });

  it("loads the queue and labels a case as fraud", async () => {
    setToken("t");
    const calls: [string, RequestInit | undefined][] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      calls.push([String(input), init]);
      const body = init?.method === "POST" ? row({ status: "CONFIRMED_FRAUD" }) : [row()];
      return new Response(JSON.stringify(body), { status: 200 });
    });
    render(<MemoryRouter><Cases /></MemoryRouter>);
    expect(await screen.findByText("C-T1")).toBeInTheDocument();
    expect(calls[0][0]).toBe("http://localhost:8003/v1/cases?limit=50&status=OPEN");
    fireEvent.click(screen.getByRole("button", { name: "Fraud" }));
    await waitFor(() => expect(calls.some(([u]) => u.endsWith("/v1/cases/C-T1/label"))).toBe(true));
    const post = calls.find(([u]) => u.endsWith("/label"))!;
    expect(JSON.parse(String(post[1]?.body))).toMatchObject({ is_fraud: true });
  });

  it("shows server errors", async () => {
    setToken("t");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "forbidden" }), { status: 403 }),
    );
    render(<MemoryRouter><Cases /></MemoryRouter>);
    expect(await screen.findByRole("alert")).toHaveTextContent("forbidden");
  });
});
