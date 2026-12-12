import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// mapbox-gl needs WebGL; tests only check the no-token fallback and pure helpers.
vi.mock("mapbox-gl", () => ({ default: {} }));
vi.mock("mapbox-gl/dist/mapbox-gl.css", () => ({}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
});
