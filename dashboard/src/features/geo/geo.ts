import distance from "@turf/distance";
import { point } from "@turf/helpers";
import type { GeoCollection, ImpossibleTravel } from "@/services/endpoints";

export const MAPBOX_TOKEN = (import.meta.env.VITE_MAPBOX_TOKEN as string | undefined) ?? "";
export const INDIA_CENTER: [number, number] = [78.9629, 22.5937];

export interface CityStat {
  city: string;
  count: number;
  flagged: number;
  amount: number;
  lon: number;
  lat: number;
}

/** Aggregate real points by city (used for the hotspot list and when no map token is configured). */
export function cityStats(fc: GeoCollection): CityStat[] {
  const by = new Map<string, CityStat>();
  for (const f of fc.features) {
    const city = f.properties.city ?? "Unknown";
    const s = by.get(city) ?? { city, count: 0, flagged: 0, amount: 0, lon: 0, lat: 0 };
    s.count += 1;
    s.amount += f.properties.amount;
    if (f.properties.decision === "REVIEW" || f.properties.decision === "DECLINE") s.flagged += 1;
    s.lon += f.geometry.coordinates[0];
    s.lat += f.geometry.coordinates[1];
    by.set(city, s);
  }
  return [...by.values()].map((s) => ({ ...s, lon: s.lon / s.count, lat: s.lat / s.count }))
    .sort((a, b) => b.flagged - a.flagged || b.count - a.count);
}

/** Straight-line km between two points (Turf), shown next to the server's figure for impossible travel. */
export function travelKm(t: ImpossibleTravel): number {
  return distance(point([t.from.lon, t.from.lat]), point([t.to.lon, t.to.lat]), { units: "kilometers" });
}

/** GeoJSON lines for impossible-travel pairs. */
export function travelLines(items: ImpossibleTravel[]) {
  return {
    type: "FeatureCollection" as const,
    features: items.map((t) => ({
      type: "Feature" as const,
      properties: { payer_id: t.payer_id, kmh: t.kmh },
      geometry: { type: "LineString" as const, coordinates: [[t.from.lon, t.from.lat], [t.to.lon, t.to.lat]] },
    })),
  };
}
