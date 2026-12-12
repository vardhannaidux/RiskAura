import mapboxgl from "mapbox-gl";
import "mapbox-gl/dist/mapbox-gl.css";
import { useEffect, useRef } from "react";
import type { Decision, TxnRow } from "@/lib/placeholder";

const ENV_TOKEN = import.meta.env.VITE_MAPBOX_TOKEN as string | undefined;
export const COLORS: Record<Decision, string> = { APPROVE: "#22c55e", REVIEW: "#f59e0b", DECLINE: "#ef4444" };
const MAX_MARKERS = 500;

/** Most recent transactions first, capped, with valid coordinates only. */
export function visibleTxns(txns: TxnRow[], max = MAX_MARKERS): TxnRow[] {
  return txns.filter((t) => Number.isFinite(t.lat) && Number.isFinite(t.lon)).slice(0, max);
}

export function Legend() {
  return (
    <div className="flex gap-4 text-xs text-muted-foreground">
      {(Object.keys(COLORS) as Decision[]).map((d) => (
        <span key={d} className="flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: COLORS[d] }} />
          {d.toLowerCase()}
        </span>
      ))}
    </div>
  );
}

/** Fraud map: one marker per transaction, coloured by decision. Without a Mapbox token it shows a list. */
export function MapView({ txns, token = ENV_TOKEN }: { txns: TxnRow[]; token?: string }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<mapboxgl.Map | null>(null);
  const markers = useRef<mapboxgl.Marker[]>([]);

  // create the map once
  useEffect(() => {
    if (!token || !el.current) return;
    mapboxgl.accessToken = token;
    map.current = new mapboxgl.Map({
      container: el.current,
      style: "mapbox://styles/mapbox/dark-v11",
      center: [78.9, 22.5],
      zoom: 3.6,
    });
    return () => {
      map.current?.remove();
      map.current = null;
    };
  }, [token]);

  // refresh markers when data changes, without rebuilding the map
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    markers.current.forEach((mk) => mk.remove());
    markers.current = visibleTxns(txns).map((t) =>
      new mapboxgl.Marker({ color: COLORS[t.decision], scale: t.decision === "APPROVE" ? 0.6 : 0.9 })
        .setLngLat([t.lon, t.lat])
        .setPopup(
          new mapboxgl.Popup({ offset: 12 }).setText(
            `${t.txn_id} · ₹${t.amount.toLocaleString("en-IN")} · ${t.decision}${t.reason ? ` · ${t.reason}` : ""}`,
          ),
        )
        .addTo(m),
    );
  }, [txns, token]);

  if (!token) {
    const flagged = visibleTxns(txns).filter((t) => t.decision !== "APPROVE").slice(0, 8);
    return (
      <div className="space-y-2 rounded-lg border border-dashed border-border p-4 text-sm">
        <p className="text-muted-foreground">Set VITE_MAPBOX_TOKEN in dashboard/.env.local to show the live map.</p>
        <ul aria-label="Flagged transactions by city" className="space-y-1">
          {flagged.map((t) => (
            <li key={t.txn_id} className="flex justify-between gap-2">
              <span>{t.city}</span>
              <span style={{ color: COLORS[t.decision] }}>{t.decision}</span>
              <span>₹{t.amount.toLocaleString("en-IN")}</span>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <div ref={el} className="h-80 rounded-lg" data-testid="map" />
      <Legend />
    </div>
  );
}
