import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { useAuthStore } from "@/store/auth";
import { useLiveStore } from "@/store/live";

// three.js scenes need WebGL: render an empty placeholder. SVG illustration animations (GSAP) are no-ops.
vi.mock("@/components/aura/Scene", () => ({ Scene: ({ className }: { className?: string }) => <div aria-hidden data-testid="scene" className={className} /> }));
vi.mock("@/components/aura/useGsap", () => ({ useGsap: () => undefined, gsap: {} }));
window.scrollTo = () => undefined;   // jsdom does not implement scrolling
// smooth scrolling has no layout to drive in jsdom
vi.mock("lenis", () => ({ default: class { on() {} raf() {} destroy() {} } }));
// mapbox-gl needs WebGL; tests only check the no-token fallback and pure helpers.
vi.mock("mapbox-gl", () => ({ default: {} }));
vi.mock("mapbox-gl/dist/mapbox-gl.css", () => ({}));
// canvas charts cannot draw in jsdom: render their accessible label instead
vi.mock("@/components/charts/EChart", () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}));
vi.mock("cytoscape-dagre", () => ({ default: () => undefined }));
vi.mock("cytoscape", () => {
  const cy = { on: vi.fn(), destroy: vi.fn(), layout: vi.fn(() => ({ run: vi.fn(), stop: vi.fn() })),
    elements: vi.fn(() => ({ removeClass: vi.fn(() => ({ unselect: vi.fn() })), not: vi.fn(() => ({ addClass: vi.fn() })) })),
    getElementById: vi.fn(() => ({ empty: () => true })) };
  const f = Object.assign(vi.fn(() => cy), { use: vi.fn() });
  return { default: f };
});

// jsdom gaps used by Radix and the virtual table
if (!("ResizeObserver" in globalThis)) {
  (globalThis as unknown as { ResizeObserver: unknown }).ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
}
if (!window.matchMedia) {
  window.matchMedia = (q: string) => ({ matches: false, media: q, onchange: null, addListener: () => {}, removeListener: () => {},
    addEventListener: () => {}, removeEventListener: () => {}, dispatchEvent: () => false }) as MediaQueryList;
}
Element.prototype.scrollIntoView ??= () => {};
Element.prototype.hasPointerCapture ??= () => false;

afterEach(() => {
  cleanup();
  localStorage.clear();
  useAuthStore.setState({ token: null, session: null, reason: null });
  useLiveStore.getState().reset();
  vi.restoreAllMocks();
});
