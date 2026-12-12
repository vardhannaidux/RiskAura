import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AlertList } from "@/components/AlertList";
import { MOTION_MS, prefersReducedMotion } from "@/lib/motion";
import type { AlertEvent } from "@/lib/types";

const { gsapMock, ctx } = vi.hoisted(() => {
  const ctx = { revert: vi.fn() };
  const gsapMock = {
    registerPlugin: vi.fn(),
    context: vi.fn((fn: () => void) => {
      fn();
      return ctx;
    }),
    from: vi.fn(),
  };
  return { gsapMock, ctx };
});
vi.mock("gsap", () => ({ gsap: gsapMock }));
vi.mock("gsap/ScrollTrigger", () => ({ ScrollTrigger: {} }));

import Overview from "@/pages/Overview";

const alert = (id: string, over: Partial<AlertEvent> = {}): AlertEvent => ({
  alert_id: id, created_at: 1, kind: "TXN_DECLINED", severity: "HIGH",
  subject_ids: ["U1"], summary: `summary ${id}`, ...over,
});

function setReducedMotion(matches: boolean) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn().mockImplementation((q: string) => ({
      matches: q === "(prefers-reduced-motion: reduce)" ? matches : false,
      media: q, onchange: null, addListener: vi.fn(), removeListener: vi.fn(),
      addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn(),
    })),
  });
}

describe("motion helpers", () => {
  it("keeps every animation under 300 ms", () => {
    expect(MOTION_MS).toBeLessThan(300);
  });

  it("reads the reduced-motion preference and defaults to false without matchMedia", () => {
    setReducedMotion(true);
    expect(prefersReducedMotion()).toBe(true);
    setReducedMotion(false);
    expect(prefersReducedMotion()).toBe(false);
    Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: undefined });
    expect(prefersReducedMotion()).toBe(false);
  });
});

describe("AlertList", () => {
  it("renders alerts newest first with severity and summary", () => {
    setReducedMotion(false);
    render(<AlertList alerts={[alert("A2"), alert("A1", { severity: "LOW" })]} />);
    const items = within(screen.getByRole("list", { name: "Alerts" })).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("summary A2");
    expect(items[1]).toHaveTextContent("LOW");
  });
});

describe("Overview landing page", () => {
  it("explains the pipeline stages", () => {
    setReducedMotion(false);
    render(<Overview />);
    expect(screen.getByRole("heading", { name: /real-time upi fraud detection/i })).toBeInTheDocument();
    for (const stage of ["Gateway", "Features", "Scoring", "Realtime", "Case queue"]) {
      expect(screen.getByText(new RegExp(`\\d\\. ${stage}`))).toBeInTheDocument();
    }
  });

  it("runs scroll-triggered GSAP reveals and reverts them on unmount", () => {
    setReducedMotion(false);
    const { unmount } = render(<Overview />);
    expect(gsapMock.context).toHaveBeenCalledTimes(1);
    expect(gsapMock.from).toHaveBeenCalled();
    for (const [, vars] of gsapMock.from.mock.calls as [string, { duration: number }][]) {
      expect(vars.duration).toBeLessThan(0.3);
    }
    unmount();
    expect(ctx.revert).toHaveBeenCalled();
  });

  it("skips GSAP entirely under prefers-reduced-motion", () => {
    setReducedMotion(true);
    render(<Overview />);
    expect(gsapMock.context).not.toHaveBeenCalled();
    expect(gsapMock.from).not.toHaveBeenCalled();
    expect(screen.getByText(/what the design guarantees/i)).toBeVisible();
  });
});
