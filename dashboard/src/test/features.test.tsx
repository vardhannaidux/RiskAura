import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "vitest-axe";
import { beforeEach, describe, expect, it, vi } from "vitest";
import CasesPage from "@/features/cases/CasesPage";
import { filterNetwork, fromRing, nodeStats } from "@/features/graph/model";
import { cityStats } from "@/features/geo/geo";
import { mixSeries, percentile, riskHistogram } from "@/features/overview/charts";
import SystemPage from "@/features/system/SystemPage";
import TransactionsPage from "@/features/transactions/TransactionsPage";
import { formatInr, formatInrCompact, formatIst } from "@/lib/format";
import type { CaseRow } from "@/lib/types";
import type { Ring, TxnRow } from "@/services/endpoints";
import { renderPage, signIn } from "./utils";

const api = vi.hoisted(() => ({
  listTransactions: vi.fn(), getTransaction: vi.fn(), systemHealth: vi.fn(), systemMetrics: vi.fn(), auditTrail: vi.fn(),
  listCases: vi.fn(), assignCase: vi.fn(), labelCase: vi.fn(),
}));
vi.mock("@/services/endpoints", async (orig) => ({ ...(await orig<object>()), ...api }));
vi.mock("@/lib/cases", async (orig) => ({ ...(await orig<object>()), listCases: api.listCases, assignCase: api.assignCase, labelCase: api.labelCase }));

const row = (id: string, over: Partial<TxnRow> = {}): TxnRow => ({
  txn_id: id, payer_id: "U1", payee_id: "U2", payer_vpa: "u***@ok", payee_vpa: null, amount: 1500, event_time: 1_800_000_000_000,
  risk_score: 0.9, decision: "DECLINE", reason_codes: ["Payment from a new device"], latency_ms: 12, model_version: "m1",
  city: "Pune", lat: 18.5, lon: 73.8, channel: "APP", txn_type: "P2P", degraded: false, ...over,
});

describe("formatting", () => {
  it("formats rupees the Indian way and times in IST", () => {
    expect(formatInr(123456)).toBe("₹1,23,456");
    expect(formatInrCompact(36_800_000)).toBe("₹3.68 Cr");
    expect(formatInrCompact(495_000)).toBe("₹4.95 L");
    expect(formatIst(Date.UTC(2026, 11, 13, 12, 0, 0))).toContain("17:30:00 IST");
  });
});

describe("control-room maths", () => {
  it("buckets decisions by type and bins risk scores", () => {
    const now = 1_000_000;
    const d = (decision: "APPROVE" | "REVIEW" | "DECLINE", t: number, s: number) =>
      ({ txn_id: `${t}${decision}`, payer_id: "U", decided_at: t, decision, risk_score: s, layer_scores: {}, reason_codes: [], model_version: "m", latency_ms: 5 });
    const s = mixSeries([d("APPROVE", now - 1000, 0.1), d("DECLINE", now - 1000, 0.95), d("REVIEW", now - 10 * 60_000, 0.5)], now);
    expect(s.at(-1)).toMatchObject({ approve: 1, decline: 1 });
    expect(s.reduce((a, b) => a + b.review, 0)).toBe(1);
    const h = riskHistogram([d("DECLINE", 1, 1), d("APPROVE", 1, 0)]);
    expect(h[19]).toBe(1);
    expect(h[0]).toBe(1);
    expect(percentile([5, 1, 9, 3], 0.99)).toBe(9);
  });
});

describe("graph model", () => {
  const ring: Ring = { id: "r", size: 3, members: ["A", "B", "C"], total_inr: 300, flagged_share: 1,
    edges: [{ source: "A", target: "B", kind: "money", amount: 200, count: 1 }, { source: "B", target: "C", kind: "money", amount: 190, count: 1 },
      { source: "A", target: "C", kind: "shared_device", amount: 0, count: 1 }],
    central: [{ account_id: "B", degree: 2, pagerank: 0.5 }] };

  it("computes flows and filters edges", () => {
    const net = fromRing(ring);
    expect(nodeStats(net, "B")).toMatchObject({ inflow: 200, outflow: 190, degree: 2 });
    expect(nodeStats(net, "A").sharedDevices).toBe(1);
    const f = filterNetwork(net, { showDevices: false, minAmount: 195 });
    expect(f.edges).toHaveLength(1);
    expect(f.nodes.map((n) => n.id).sort()).toEqual(["A", "B"]);
  });

  it("aggregates real points by city, flagged first", () => {
    const pt = (city: string, decision: "APPROVE" | "DECLINE") => ({ type: "Feature" as const, geometry: { type: "Point" as const, coordinates: [73.8, 18.5] as [number, number] },
      properties: { txn_id: city + decision, decision, risk_score: 0.5, amount: 100, city } });
    const c = cityStats({ type: "FeatureCollection", features: [pt("Pune", "APPROVE"), pt("Delhi", "DECLINE"), pt("Pune", "APPROVE")] });
    expect(c[0]).toMatchObject({ city: "Delhi", flagged: 1 });
    expect(c[1]).toMatchObject({ city: "Pune", count: 2 });
  });
});

describe("transactions explorer", () => {
  beforeEach(() => signIn("viewer"));

  it("shows server rows, then opens the detail drawer", async () => {
    api.listTransactions.mockResolvedValue({ items: [row("T1"), row("T2", { decision: "APPROVE", risk_score: 0.1 })], total: 2, page: 1, page_size: 50 });
    api.getTransaction.mockResolvedValue({ ...row("T1"), layer_scores: { gbm: 0.92, rules: 0.6 }, rules_fired: ["R004"] });
    renderPage(<TransactionsPage />, { path: "/transactions", route: "/transactions" });
    expect(await screen.findByRole("button", { name: "Open transaction T1" })).toBeInTheDocument();
    expect(screen.getByText("2 transactions · page 1 of 1")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Open transaction T1" }));
    expect(await screen.findByText("Gradient boosting")).toBeInTheDocument();
    expect(screen.getByText("R004")).toBeInTheDocument();
    expect(api.listTransactions).toHaveBeenCalledWith(expect.objectContaining({ page: 1, page_size: 50, sort: "event_time", order: "desc" }), expect.anything());
  });

  it("passes filters to the API and explains an empty result", async () => {
    api.listTransactions.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 50 });
    renderPage(<TransactionsPage />, { path: "/transactions", route: "/transactions" });
    await userEvent.selectOptions(await screen.findByLabelText("Decision"), "DECLINE");
    await waitFor(() => expect(api.listTransactions).toHaveBeenLastCalledWith(expect.objectContaining({ decision: "DECLINE" }), expect.anything()));
    expect(await screen.findByText("No transactions match these filters")).toBeInTheDocument();
  });

  it("shows the API error with a retry", async () => {
    const { ApiError } = await import("@/lib/api");
    api.listTransactions.mockRejectedValue(new ApiError(503, "case service is starting"));
    renderPage(<TransactionsPage />, { path: "/transactions", route: "/transactions" });
    expect(await screen.findByRole("alert")).toHaveTextContent("case service is starting");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});

describe("cases", () => {
  const c: CaseRow = { case_id: "C-T1", txn_id: "T1", payer_id: "U1", risk_score: 0.6, decision: "REVIEW", reason_codes: ["Large amount"],
    priority: 0.9, status: "OPEN", assigned_to: null, created_at: Date.now() - 60_000, resolved_at: null, notes: null };

  it("asks for confirmation before labelling fraud and sends the details", async () => {
    signIn("analyst");
    api.listCases.mockResolvedValue([c]);
    api.labelCase.mockResolvedValue({ ...c, status: "CONFIRMED_FRAUD" });
    const user = userEvent.setup();
    renderPage(<CasesPage />, { path: "/cases", route: "/cases" });
    await user.click(await screen.findByRole("button", { name: "Fraud" }));
    expect(screen.getByRole("dialog", { name: "Confirm fraud" })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Fraud type"), "velocity_burst");
    await user.type(screen.getByLabelText(/Notes/), "same device as last week");
    await user.click(screen.getByRole("button", { name: "Confirm fraud" }));
    await waitFor(() => expect(api.labelCase).toHaveBeenCalledWith("C-T1", true, "velocity_burst", "same device as last week"));
  });

  it("is read-only for viewers", async () => {
    signIn("viewer");
    api.listCases.mockResolvedValue([c]);
    renderPage(<CasesPage />, { path: "/cases", route: "/cases" });
    expect(await screen.findByText("view only")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Fraud" })).toBeNull();
  });
});

describe("system health", () => {
  it("renders every component with text status and the overall verdict", async () => {
    signIn("viewer");
    api.systemHealth.mockResolvedValue({ status: "degraded", checked_at: Date.now(),
      services: [{ name: "scoring", status: "ok", latency_ms: 8, error: null }, { name: "case", status: "down", latency_ms: 1000, error: "timed out" }],
      dependencies: [{ name: "redis", status: "ok", latency_ms: 1, error: null }], consumer_lag: [{ group: "scoring", lag: 3, partitions: 6 }] });
    api.systemMetrics.mockResolvedValue({ available: false, reason: "PROMETHEUS_URL is not set" });
    const { container } = renderPage(<SystemPage />, { path: "/system", route: "/system" });
    expect(await screen.findByText(/Some components are degraded/)).toBeInTheDocument();
    expect(screen.getByText("timed out")).toBeInTheDocument();
    expect(screen.getAllByText("Down").length).toBeGreaterThan(0);
    expect(screen.getByText(/PROMETHEUS_URL is not set/)).toBeInTheDocument();
    expect((await axe(container)).violations).toEqual([]);
  });
});
