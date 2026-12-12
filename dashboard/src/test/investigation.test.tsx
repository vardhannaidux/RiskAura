import { render, screen } from "@testing-library/react";
import cytoscape from "cytoscape";
import { describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { setToken } from "@/lib/api";
import { communities, COMMUNITY_COLORS, toElements } from "@/lib/graph";
import { type Investigation, loadInvestigation } from "@/lib/investigation";
import { SAMPLE_INVESTIGATION } from "@/lib/investigation.sample";
import Graph from "@/pages/Graph";
import Investigation_ from "@/pages/Investigation";

vi.mock("cytoscape", () => ({
  default: vi.fn(() => ({ destroy: vi.fn(), layout: vi.fn(() => ({ run: vi.fn(), stop: vi.fn() })) })),
}));

const edge = (source: string, target: string) => ({ source, target });

describe("communities", () => {
  it("splits two cliques joined by one edge into two communities", () => {
    const nodes = ["a", "b", "c", "x", "y", "z"];
    const edges = [
      edge("a", "b"), edge("b", "c"), edge("a", "c"),
      edge("x", "y"), edge("y", "z"), edge("x", "z"),
      edge("c", "x"),
    ];
    const comm = communities(nodes, edges);
    expect(comm.a).toBe(comm.b);
    expect(comm.b).toBe(comm.c);
    expect(comm.x).toBe(comm.y);
    expect(comm.y).toBe(comm.z);
    expect(comm.a).not.toBe(comm.x);
    expect(comm.a).toBe(0); // renumbered by first appearance
  });

  it("is deterministic and ignores edges to unknown nodes", () => {
    const edges = [edge("a", "b"), edge("b", "ghost")];
    expect(communities(["a", "b"], edges)).toEqual(communities(["b", "a"], edges));
  });
});

describe("toElements", () => {
  it("marks the subject, colours nodes by community and labels edge kinds", () => {
    const els = toElements(SAMPLE_INVESTIGATION);
    const nodes = els.filter((e) => "community" in e.data);
    const root = nodes.find((n) => n.data.root);
    expect(root?.data.id).toBe(SAMPLE_INVESTIGATION.account_id);
    for (const n of nodes) expect(COMMUNITY_COLORS).toContain(n.data.color);
    const shared = els.find((e) => e.data.kind === "shared_device");
    expect(shared?.data.label).toMatch(/shared/);
    expect(els.filter((e) => e.data.source).length).toBe(SAMPLE_INVESTIGATION.linked_accounts.edges.length);
  });
});

describe("loadInvestigation", () => {
  it("uses live data when the case service answers", async () => {
    const live: Investigation = { ...SAMPLE_INVESTIGATION, sample: undefined, account_id: "U-LIVE" };
    const s = await loadInvestigation("U-LIVE", async () => live);
    expect(s).toMatchObject({ source: "live", error: null });
    expect(s.data.account_id).toBe("U-LIVE");
  });

  it("falls back to the sample ring and keeps the reason", async () => {
    const s = await loadInvestigation("U-LIVE", () => Promise.reject(new Error("down")));
    expect(s.source).toBe("sample");
    expect(s.error).toBe("down");
    expect(s.data.sample).toBe(true);
  });
});

describe("Investigation page", () => {
  it("asks for sign-in without a token", () => {
    render(<MemoryRouter initialEntries={["/investigate"]}><Investigation_ /></MemoryRouter>);
    expect(screen.getByRole("form", { name: "Sign in" })).toBeInTheDocument();
  });

  it("shows timeline, devices and the decision reasons for an account", async () => {
    setToken("t");
    const body: Investigation = { ...SAMPLE_INVESTIGATION, account_id: "U-SAMPLE-A", masked: true, sample: undefined };
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(body), { status: 200 }));
    render(<MemoryRouter initialEntries={["/investigate?account=U-SAMPLE-A"]}><Investigation_ /></MemoryRouter>);
    expect(await screen.findByText("Why the latest decision was made")).toBeInTheDocument();
    expect(String(spy.mock.calls[0][0])).toBe("http://localhost:8003/v1/accounts/U-SAMPLE-A?timeline_limit=100");
    expect(screen.getByText(/PII masked/)).toBeInTheDocument();
    expect(screen.getByText("amount 12x the usual")).toBeInTheDocument();
    expect(screen.getAllByText("U-SAMPLE-F", { exact: false }).length).toBeGreaterThan(0);
    expect(screen.getByRole("img", { name: /Linked-account graph/ })).toBeInTheDocument();
  });

  it("shows server errors", async () => {
    setToken("t");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "forbidden" }), { status: 403 }));
    render(<MemoryRouter initialEntries={["/investigate?account=U1"]}><Investigation_ /></MemoryRouter>);
    expect(await screen.findByRole("alert")).toHaveTextContent("forbidden");
  });
});

describe("Mule rings page", () => {
  it("draws the sample ring with a community legend when nothing is loaded", () => {
    render(<MemoryRouter><Graph /></MemoryRouter>);
    expect(screen.getByText("Sample ring")).toBeInTheDocument();
    expect(vi.mocked(cytoscape)).toHaveBeenCalled();
    expect(screen.getByRole("list", { name: "Community legend" })).toBeInTheDocument();
  });
});
