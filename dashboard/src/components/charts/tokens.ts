/** Resolve a design token (CSS variable holding an HSL triplet) to a colour string for canvas charts. */
export function tok(name: string, alpha = 1): string {
  if (typeof window === "undefined") return "#888";
  const v = getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
  return v ? `hsl(${v} / ${alpha})` : "#888";
}

export const DECISION_COLOR = { APPROVE: "ok", REVIEW: "warn", DECLINE: "danger" } as const;
