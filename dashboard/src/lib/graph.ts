// Pure helpers for the mule-ring graph: Cytoscape elements and deterministic community labels.
import type { Investigation } from "@/lib/investigation";

export const COMMUNITY_COLORS = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#9333ea", "#0891b2", "#db2777", "#65a30d"];

/**
 * Community detection by greedy modularity moves (the first phase of Louvain) on the undirected subgraph.
 * Deterministic: nodes are visited in sorted order, ties go to the smaller community, and communities are
 * renumbered 0..k-1 by first appearance. Small graphs only (the investigation API caps the neighbourhood).
 */
export function communities(nodes: string[], edges: { source: string; target: string }[], maxIter = 20): Record<string, number> {
  const ids = [...new Set(nodes)].sort();
  const index = new Map(ids.map((n, i) => [n, i]));
  const nbrs: Map<number, number>[] = ids.map(() => new Map());
  let m2 = 0; // 2m: every undirected edge counts twice
  for (const e of edges) {
    const a = index.get(e.source);
    const b = index.get(e.target);
    if (a === undefined || b === undefined || a === b) continue;
    nbrs[a].set(b, (nbrs[a].get(b) ?? 0) + 1);
    nbrs[b].set(a, (nbrs[b].get(a) ?? 0) + 1);
    m2 += 2;
  }
  const comm = ids.map((_, i) => i);
  const deg = nbrs.map((nb) => [...nb.values()].reduce((s, w) => s + w, 0));
  const tot = [...deg];
  if (m2 > 0) {
    for (let it = 0; it < maxIter; it++) {
      let moved = false;
      for (let i = 0; i < ids.length; i++) {
        const own = comm[i];
        const linkTo = new Map<number, number>();
        for (const [j, w] of nbrs[i]) linkTo.set(comm[j], (linkTo.get(comm[j]) ?? 0) + w);
        // remove i from its community, then pick the best community (including its old one)
        tot[own] -= deg[i];
        const gain = (c: number) => (linkTo.get(c) ?? 0) - (tot[c] * deg[i]) / m2;
        let best = own;
        let bestGain = gain(own);
        for (const c of [...linkTo.keys()].sort((x, y) => x - y)) {
          const g = gain(c);
          if (g > bestGain + 1e-12) {
            best = c;
            bestGain = g;
          }
        }
        tot[best] += deg[i];
        if (best !== own) {
          comm[i] = best;
          moved = true;
        }
      }
      if (!moved) break;
    }
  }
  const renumber = new Map<number, number>();
  const out: Record<string, number> = {};
  ids.forEach((n, i) => {
    if (!renumber.has(comm[i])) renumber.set(comm[i], renumber.size);
    out[n] = renumber.get(comm[i])!;
  });
  return out;
}

export interface GraphElement {
  data: Record<string, string | number | boolean>;
}

/** Cytoscape elements for an investigation: nodes coloured by community, edges by kind. */
export function toElements(inv: Investigation): GraphElement[] {
  const { nodes, edges } = inv.linked_accounts;
  const ids = new Set(nodes.map((n) => n.account_id));
  for (const e of edges) {
    ids.add(e.source);
    ids.add(e.target);
  }
  const comm = communities([...ids], edges);
  const hops = new Map(nodes.map((n) => [n.account_id, n.hops]));
  const elements: GraphElement[] = [...ids].sort().map((id) => {
    const c = comm[id] ?? 0;
    return {
      data: {
        id,
        label: id,
        community: c,
        color: COMMUNITY_COLORS[c % COMMUNITY_COLORS.length],
        root: id === inv.account_id,
        hops: hops.get(id) ?? 0,
      },
    };
  });
  edges.forEach((e, i) =>
    elements.push({
      data: {
        id: `e${i}`,
        source: e.source,
        target: e.target,
        kind: e.kind,
        count: e.count,
        label: e.kind === "money" ? `${e.count} txn` : `${e.count} shared`,
      },
    }),
  );
  return elements;
}
