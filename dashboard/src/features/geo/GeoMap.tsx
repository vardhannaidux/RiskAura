import mapboxgl from "mapbox-gl";
import "mapbox-gl/dist/mapbox-gl.css";
import { Layers, MapPinOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui/misc";
import { formatInrCompact, formatNumber } from "@/lib/format";
import type { GeoCollection, ImpossibleTravel } from "@/services/endpoints";
import { useUiStore } from "@/store/ui";
import { cityStats, INDIA_CENTER, MAPBOX_TOKEN, travelLines } from "./geo";

type Mode = "clusters" | "heatmap";

/**
 * India transaction map on real simulator coordinates: clustered circles (coloured by flagged share) or a
 * density heatmap, plus impossible-travel lines. Without a Mapbox token it falls back to a city table.
 */
export default function GeoMap({ data, travel = [], height = 380, focus }: {
  data: GeoCollection;
  travel?: ImpossibleTravel[];
  height?: number;
  focus?: boolean;   // fit to the points (account view) instead of all-India
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<mapboxgl.Map | null>(null);
  const [mode, setMode] = useState<Mode>("clusters");
  const [ready, setReady] = useState(false);
  const theme = useUiStore((s) => s.theme);

  useEffect(() => {
    if (!MAPBOX_TOKEN || !box.current) return;
    mapboxgl.accessToken = MAPBOX_TOKEN;
    const m = new mapboxgl.Map({
      container: box.current,
      style: theme === "dark" ? "mapbox://styles/mapbox/dark-v11" : "mapbox://styles/mapbox/light-v11",
      center: INDIA_CENTER, zoom: 3.6, attributionControl: true, cooperativeGestures: true,
    });
    m.addControl(new mapboxgl.NavigationControl({ showCompass: false }), "top-right");
    m.on("load", () => {
      m.addSource("txns", { type: "geojson", data: { type: "FeatureCollection", features: [] }, cluster: true, clusterRadius: 40,
        clusterProperties: { flagged: ["+", ["case", ["in", ["get", "decision"], ["literal", ["REVIEW", "DECLINE"]]], 1, 0]] } });
      m.addSource("txns-raw", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      m.addSource("travel", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      m.addLayer({ id: "heat", type: "heatmap", source: "txns-raw", layout: { visibility: "none" },
        paint: { "heatmap-radius": 22, "heatmap-opacity": 0.8,
          "heatmap-weight": ["case", ["in", ["get", "decision"], ["literal", ["REVIEW", "DECLINE"]]], 1, 0.25] } });
      m.addLayer({ id: "clusters", type: "circle", source: "txns", filter: ["has", "point_count"],
        paint: {
          "circle-color": ["interpolate", ["linear"], ["/", ["get", "flagged"], ["get", "point_count"]], 0, "#10b981", 0.1, "#f59e0b", 0.3, "#ef4444"],
          "circle-radius": ["step", ["get", "point_count"], 12, 25, 16, 100, 22, 500, 28],
          "circle-opacity": 0.8, "circle-stroke-width": 1, "circle-stroke-color": "#0b1220" } });
      m.addLayer({ id: "cluster-count", type: "symbol", source: "txns", filter: ["has", "point_count"],
        layout: { "text-field": ["get", "point_count_abbreviated"], "text-size": 11 }, paint: { "text-color": "#fff" } });
      m.addLayer({ id: "points", type: "circle", source: "txns", filter: ["!", ["has", "point_count"]],
        paint: { "circle-radius": 5, "circle-stroke-width": 1, "circle-stroke-color": "#0b1220",
          "circle-color": ["match", ["get", "decision"], "DECLINE", "#ef4444", "REVIEW", "#f59e0b", "APPROVE", "#10b981", "#64748b"] } });
      m.addLayer({ id: "travel", type: "line", source: "travel",
        paint: { "line-color": "#a78bfa", "line-width": 2, "line-dasharray": [2, 1.5] } });
      m.on("click", "points", (e) => {
        const p = e.features?.[0]?.properties as Record<string, string | number> | undefined;
        if (!p) return;
        const el = document.createElement("div");
        el.className = "text-xs";
        el.textContent = `${p.txn_id} · ${p.city ?? ""} · ₹${Number(p.amount).toLocaleString("en-IN")} · ${p.decision ?? "pending"}`;
        new mapboxgl.Popup({ closeButton: false }).setLngLat(e.lngLat).setDOMContent(el).addTo(m);
      });
      m.on("click", "clusters", (e) => {
        const f = e.features?.[0];
        const src = m.getSource("txns") as mapboxgl.GeoJSONSource;
        if (!f) return;
        src.getClusterExpansionZoom(f.properties?.cluster_id, (err, zoom) => {
          if (!err && zoom != null) m.easeTo({ center: (f.geometry as GeoJSON.Point).coordinates as [number, number], zoom });
        });
      });
      setReady(true);
    });
    map.current = m;
    return () => {
      setReady(false);
      map.current = null;
      m.remove();
    };
  }, [theme]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    (m.getSource("txns") as mapboxgl.GeoJSONSource).setData(data as GeoJSON.FeatureCollection);
    (m.getSource("txns-raw") as mapboxgl.GeoJSONSource).setData(data as GeoJSON.FeatureCollection);
    (m.getSource("travel") as mapboxgl.GeoJSONSource).setData(travelLines(travel) as GeoJSON.FeatureCollection);
    if (focus && data.features.length) {
      const b = new mapboxgl.LngLatBounds();
      data.features.forEach((f) => b.extend(f.geometry.coordinates));
      m.fitBounds(b, { padding: 40, maxZoom: 8, duration: 0 });
    }
  }, [data, travel, ready, focus]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const show = (id: string, on: boolean) => m.setLayoutProperty(id, "visibility", on ? "visible" : "none");
    show("heat", mode === "heatmap");
    ["clusters", "cluster-count", "points"].forEach((id) => show(id, mode === "clusters"));
  }, [mode, ready]);

  const cities = cityStats(data).slice(0, 8);

  if (!MAPBOX_TOKEN) {
    return (
      <div className="space-y-2">
        <p className="flex items-center gap-2 text-xs text-muted-foreground"><MapPinOff className="h-3.5 w-3.5" aria-hidden />
          Map tiles need VITE_MAPBOX_TOKEN; showing the same real points by city.</p>
        <CityTable cities={cities} />
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <div className="relative overflow-hidden rounded-lg border border-border" style={{ height }}>
        <div ref={box} className="absolute inset-0" role="img"
          aria-label={`Map of ${data.features.length} transactions; top city ${cities[0]?.city ?? "none"}`} />
        <div className="absolute left-2 top-2 flex gap-1 rounded-md border border-border bg-elevated/90 p-1 text-xs backdrop-blur">
          <Layers className="ml-1 h-3.5 w-3.5 self-center text-muted-foreground" aria-hidden />
          {(["clusters", "heatmap"] as Mode[]).map((m) => (
            <button key={m} onClick={() => setMode(m)} aria-pressed={mode === m}
              className={`rounded px-2 py-1 capitalize ${mode === m ? "bg-primary/20 text-foreground" : "text-muted-foreground hover:text-foreground"}`}>{m}</button>
          ))}
        </div>
        {travel.length > 0 && (
          <Badge tone="secondary" className="absolute bottom-2 left-2">{travel.length} impossible-travel {travel.length === 1 ? "pair" : "pairs"}</Badge>
        )}
      </div>
      <details className="text-sm">
        <summary className="cursor-pointer text-xs text-muted-foreground">Same data as a table (top cities)</summary>
        <CityTable cities={cities} />
      </details>
    </div>
  );
}

function CityTable({ cities }: { cities: ReturnType<typeof cityStats> }) {
  if (!cities.length) return <p className="text-sm text-muted-foreground">No located transactions yet.</p>;
  return (
    <table className="w-full text-left text-sm">
      <thead className="text-xs text-muted-foreground"><tr><th className="py-1">City</th><th>Txns</th><th>Flagged</th><th>Value</th></tr></thead>
      <tbody className="tabular">
        {cities.map((c) => (
          <tr key={c.city} className="border-t border-border">
            <td className="py-1.5">{c.city}</td><td>{formatNumber(c.count)}</td>
            <td className={c.flagged ? "text-danger" : ""}>{formatNumber(c.flagged)}</td><td>{formatInrCompact(c.amount)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
