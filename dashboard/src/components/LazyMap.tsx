import { lazy, Suspense } from "react";
import type { ComponentProps } from "react";
import type { MapView as MapViewType } from "@/components/MapView";

// Mapbox GL is ~1.7 MB: load it after the rest of the page so the live numbers appear first.
const MapView = lazy(() => import("@/components/MapView").then((m) => ({ default: m.MapView })));

export function LazyMap(props: ComponentProps<typeof MapViewType>) {
  return (
    <Suspense fallback={<div className="h-80 animate-pulse rounded-lg bg-muted/40 motion-reduce:animate-none" aria-label="Loading map" />}>
      <MapView {...props} />
    </Suspense>
  );
}
