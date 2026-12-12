import cytoscape, { type Core } from "cytoscape";
import { useEffect, useRef } from "react";
import { COMMUNITY_COLORS, toElements } from "@/lib/graph";
import type { Investigation } from "@/lib/investigation";
import { MOTION_MS, prefersReducedMotion } from "@/lib/motion";

/** Account neighbourhood as a Cytoscape graph: nodes coloured by community, money vs shared-device edges. */
export function RingGraph({ inv }: { inv: Investigation }) {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!container.current) return;
    const reduced = prefersReducedMotion();
    const cy: Core = cytoscape({
      container: container.current,
      elements: toElements(inv) as cytoscape.ElementDefinition[],
      style: [
        { selector: "node", style: { "background-color": "data(color)", label: "data(label)", "font-size": 9, color: "#374151", "text-valign": "bottom", "text-margin-y": 4, width: 16, height: 16 } },
        { selector: "node[?root]", style: { width: 26, height: 26, "border-width": 3, "border-color": "#111827" } },
        { selector: "edge", style: { width: 2, "line-color": "#9ca3af", "curve-style": "bezier", label: "data(label)", "font-size": 8, color: "#6b7280", "text-rotation": "autorotate" } },
        { selector: 'edge[kind = "shared_device"]', style: { "line-style": "dashed", "line-color": "#f59e0b" } },
      ],
      layout: { name: "cose", animate: !reduced, animationDuration: MOTION_MS, fit: true, padding: 24 } as cytoscape.LayoutOptions,
      userZoomingEnabled: true,
      userPanningEnabled: true,
    });
    return () => cy.destroy();
  }, [inv]);

  const communities = new Set(toElements(inv).filter((e) => "community" in e.data).map((e) => e.data.community)).size;
  return (
    <div className="space-y-2">
      <div
        ref={container}
        role="img"
        aria-label={`Linked-account graph for ${inv.account_id}: ${inv.linked_accounts.nodes.length} accounts, ${communities} communities`}
        className="h-80 w-full rounded-lg border border-border bg-card"
      />
      <ul className="flex flex-wrap gap-3 text-xs text-muted-foreground" aria-label="Community legend">
        {Array.from({ length: communities }, (_, i) => (
          <li key={i} className="flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: COMMUNITY_COLORS[i % COMMUNITY_COLORS.length] }} />
            Community {i + 1}
          </li>
        ))}
        <li>Dashed amber edge = shared device</li>
      </ul>
    </div>
  );
}
