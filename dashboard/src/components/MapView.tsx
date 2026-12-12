import mapboxgl from "mapbox-gl";
import "mapbox-gl/dist/mapbox-gl.css";
import { useEffect, useRef } from "react";
import type { TxnRow } from "@/lib/placeholder";

const TOKEN = import.meta.env.VITE_MAPBOX_TOKEN as string | undefined;
const COLORS = { APPROVE: "#22c55e", REVIEW: "#f59e0b", DECLINE: "#ef4444" } as const;

/** Live transaction map. Without VITE_MAPBOX_TOKEN it renders a notice instead of failing. */
export function MapView({ txns }: { txns: TxnRow[] }) {
  const el = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!TOKEN || !el.current) return;
    mapboxgl.accessToken = TOKEN;
    const map = new mapboxgl.Map({
      container: el.current,
      style: "mapbox://styles/mapbox/dark-v11",
      center: [78.9, 22.5],
      zoom: 3.6,
    });
    txns.forEach((t) =>
      new mapboxgl.Marker({ color: COLORS[t.decision] }).setLngLat([t.lon, t.lat]).addTo(map),
    );
    return () => map.remove();
  }, [txns]);

  if (!TOKEN) {
    return (
      <div className="flex h-80 items-center justify-center rounded-lg border border-dashed border-border text-sm text-muted-foreground">
        Set VITE_MAPBOX_TOKEN in dashboard/.env.local to show the live map.
      </div>
    );
  }
  return <div ref={el} className="h-80 rounded-lg" />;
}
