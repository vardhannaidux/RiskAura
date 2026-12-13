import cytoscape, { type Core } from "cytoscape";
import dagre from "cytoscape-dagre";
import { useEffect, useRef } from "react";
import { tok } from "@/components/charts/tokens";
import { useUiStore } from "@/store/ui";
import type { Network } from "./model";

cytoscape.use(dagre);

export type LayoutName = "dagre" | "breadthfirst" | "cose" | "concentric";

const LAYOUTS: Record<LayoutName, cytoscape.LayoutOptions> = {
  dagre: { name: "dagre", rankDir: "LR", nodeSep: 30, rankSep: 70, padding: 20 } as cytoscape.LayoutOptions,
  breadthfirst: { name: "breadthfirst", directed: true, spacingFactor: 1.1, padding: 20 },
  cose: { name: "cose", animate: false, nodeRepulsion: () => 9000, idealEdgeLength: () => 70, padding: 20 } as cytoscape.LayoutOptions,
  concentric: { name: "concentric", concentric: (n: cytoscape.NodeSingular) => n.data("weight") * 10, levelWidth: () => 2, padding: 20 } as cytoscape.LayoutOptions,
};

/**
 * Directed, weighted money-flow graph. Edge width follows the amount moved, dashed violet edges are shared
 * devices, node size follows PageRank / closeness. Selecting a node highlights its neighbourhood.
 */
export function NetworkGraph({ net, layout, selected, onSelect, height = 520 }: {
  net: Network; layout: LayoutName; selected: string | null; onSelect: (id: string | null) => void; height?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const theme = useUiStore((s) => s.theme);

  useEffect(() => {
    if (!box.current) return;
    const maxAmt = Math.max(1, ...net.edges.map((e) => e.amount));
    const fg = tok("foreground"), muted = tok("muted-foreground"), bg = tok("background");
    const c = cytoscape({
      container: box.current,
      elements: [
        ...net.nodes.map((n) => ({ data: { id: n.id, label: n.id, weight: n.weight, central: n.central ? 1 : 0 } })),
        ...net.edges.map((e, i) => ({ data: { id: `e${i}`, source: e.source, target: e.target, kind: e.kind,
          w: e.kind === "money" ? 1 + 5 * Math.sqrt(e.amount / maxAmt) : 1.5,
          label: e.kind === "money" ? `₹${Math.round(e.amount).toLocaleString("en-IN")}` : "device" } })),
      ],
      style: [
        { selector: "node", style: { "background-color": tok("primary"), width: "mapData(weight, 0, 1, 14, 38)", height: "mapData(weight, 0, 1, 14, 38)",
          label: "data(label)", color: fg, "font-size": 10, "text-valign": "bottom", "text-margin-y": 5, "text-outline-width": 2, "text-outline-color": bg } },
        { selector: "node[central = 1]", style: { "background-color": tok("danger"), "border-width": 3, "border-color": tok("danger", 0.35) } },
        { selector: "edge", style: { width: "data(w)", "line-color": tok("muted-foreground", 0.55), "curve-style": "bezier",
          "target-arrow-shape": "triangle", "target-arrow-color": tok("muted-foreground", 0.7), "arrow-scale": 0.9,
          label: "data(label)", "font-size": 8, color: muted, "text-rotation": "autorotate",
          "text-background-color": bg, "text-background-opacity": 0.85, "text-background-padding": "2px" } },
        { selector: 'edge[kind = "shared_device"]', style: { "line-style": "dashed", "line-color": tok("secondary"), "target-arrow-shape": "none", color: tok("secondary") } },
        { selector: ".faded", style: { opacity: 0.15 } },
        { selector: "node:selected", style: { "border-width": 4, "border-color": tok("ring") } },
      ],
      layout: { name: "preset" },
      minZoom: 0.2, maxZoom: 2.5, wheelSensitivity: 0.25,
    });
    c.on("tap", "node", (e) => onSelect(e.target.id()));
    c.on("tap", (e) => { if (e.target === c) onSelect(null); });
    cy.current = c;
    return () => { cy.current = null; c.destroy(); };
    // onSelect is stable from the parent; rebuild only when the data or theme changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [net, theme]);

  useEffect(() => {
    const c = cy.current;
    if (!c) return;
    const l = c.layout(LAYOUTS[layout]);
    l.run();
    return () => { l.stop(); };
  }, [layout, net, theme]);

  useEffect(() => {
    const c = cy.current;
    if (!c) return;
    c.elements().removeClass("faded").unselect();
    if (!selected) return;
    const n = c.getElementById(selected);
    if (n.empty()) return;
    n.select();
    c.elements().not(n.closedNeighborhood()).addClass("faded");
  }, [selected, net]);

  return <div ref={box} style={{ height }} className="w-full rounded-lg border border-border bg-surface/60"
    role="img" aria-label={`Network of ${net.nodes.length} accounts and ${net.edges.length} links; table view below`} />;
}
