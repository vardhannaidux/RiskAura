// Motion helpers shared by every animated component. All durations stay under 300 ms.
export const MOTION_MS = 200;

/** True when the OS/browser asks for reduced motion. Missing matchMedia (jsdom, old browsers) means no preference. */
export function prefersReducedMotion(): boolean {
  try {
    return typeof window !== "undefined" && typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
      : false;
  } catch {
    return false;
  }
}
