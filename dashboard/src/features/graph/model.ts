import type { Investigation } from "@/lib/investigation";
import type { Ring } from "@/services/endpoints";

export interface NetNode {
  id: string;
  weight: number;        // 0..1, drives node size (PageRank in rings, closeness in account views)
  central: boolean;      // top-PageRank accounts in a ring / the investigated account
  hops?: number;
}
export interface NetEdge {
  source: string;
  target: string;
  kind: "money" | "shared_device";
  amount: number;
  count: number;
}
export interface Network {
  nodes: NetNode[];
  edges: NetEdge[];
}

export function fromRing(r: Ring): Network {
  const pr = new Map(r.central.map((c) => [c.account_id, c.pagerank]));
  const top = Math.max(...r.central.map((c) => c.pagerank), 1e-9);
  return {
    nodes: r.members.map((m) => ({ id: m, weight: (pr.get(m) ?? 0) / top, central: pr.has(m) })),
    edges: r.edges.map((e) => ({ ...e })),
  };
}

export function fromInvestigation(inv: Investigation): Network {
  const maxHop = Math.max(1, ...inv.linked_accounts.nodes.map((n) => n.hops));
  return {
    nodes: inv.linked_accounts.nodes.map((n) => ({ id: n.account_id, weight: 1 - n.hops / (maxHop + 1), central: n.hops === 0, hops: n.hops })),
    edges: inv.linked_accounts.edges.map((e) => ({ source: e.source, target: e.target, kind: e.kind, amount: e.amount ?? 0, count: e.count })),
  };
}

export interface NodeStats {
  id: string;
  inflow: number;
  outflow: number;
  degree: number;
  sharedDevices: number;
  neighbours: string[];
}

/** Money in/out, degree and neighbours of one node (graph traversal for the inspector). */
export function nodeStats(net: Network, id: string): NodeStats {
  let inflow = 0, outflow = 0, shared = 0;
  const nb = new Set<string>();
  for (const e of net.edges) {
    if (e.source !== id && e.target !== id) continue;
    nb.add(e.source === id ? e.target : e.source);
    if (e.kind === "shared_device") shared += 1;
    else if (e.target === id) inflow += e.amount;
    else outflow += e.amount;
  }
  return { id, inflow, outflow, degree: nb.size, sharedDevices: shared, neighbours: [...nb].sort() };
}

/** Apply the UI filters (edge kinds, minimum amount); nodes left without edges are dropped except the focus. */
export function filterNetwork(net: Network, opts: { showDevices: boolean; minAmount: number; keep?: string }): Network {
  const edges = net.edges.filter((e) => (e.kind === "shared_device" ? opts.showDevices : e.amount >= opts.minAmount));
  const used = new Set(edges.flatMap((e) => [e.source, e.target]));
  return { nodes: net.nodes.filter((n) => used.has(n.id) || n.id === opts.keep || n.central), edges };
}
