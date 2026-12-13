import { create } from "zustand";
import { persist } from "zustand/middleware";

// Dashboard preferences, persisted per browser.
export type Theme = "dark" | "light";
export type Density = "comfortable" | "compact";
export type MotionPref = "system" | "reduced";

interface UiState {
  theme: Theme;
  density: Density;
  motion: MotionPref;
  sidebarCollapsed: boolean;
  paletteOpen: boolean;
  set: (p: Partial<Omit<UiState, "set">>) => void;
}

export const useUiStore = create<UiState>()(
  persist(
    (set) => ({
      theme: "dark",
      density: "comfortable",
      motion: "system",
      sidebarCollapsed: false,
      paletteOpen: false,
      set: (p) => set(p),
    }),
    { name: "riskaura.ui", partialize: ({ theme, density, motion, sidebarCollapsed }) => ({ theme, density, motion, sidebarCollapsed }) },
  ),
);

/** Apply the preferences to <html> so CSS tokens follow them. */
export function applyUiPreferences(s: Pick<UiState, "theme" | "density" | "motion">): void {
  const el = document.documentElement;
  el.dataset.theme = s.theme;
  el.dataset.density = s.density;
  el.dataset.motion = s.motion;
}
