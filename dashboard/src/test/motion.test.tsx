import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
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
    to: vi.fn(),
    fromTo: vi.fn(),
    utils: { toArray: vi.fn(() => []) },
    ticker: { add: vi.fn(), remove: vi.fn(), lagSmoothing: vi.fn() },
  };
  return { gsapMock, ctx };
});
const { lenis } = vi.hoisted(() => ({ lenis: { on: vi.fn(), raf: vi.fn(), destroy: vi.fn(), ctor: vi.fn() } }));
vi.mock("gsap", () => ({ gsap: gsapMock }));
vi.mock("gsap/ScrollTrigger", () => ({ ScrollTrigger: { update: vi.fn(), refresh: vi.fn(), create: vi.fn() } }));
vi.mock("lenis", () => ({
  default: class { constructor(o: unknown) { lenis.ctor(o); } on = lenis.on; raf = lenis.raf; destroy = lenis.destroy; },
}));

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

describe("About page", () => {
  const renderAbout = () => render(<MemoryRouter><Overview /></MemoryRouter>);

  it("explains the pipeline, a worked decision, the fraud patterns and the FAQ", () => {
    setReducedMotion(false);
    renderAbout();
    expect(screen.getByRole("heading", { level: 1, name: /real-time upi fraud detection/i })).toBeInTheDocument();
    for (const stage of ["Gateway", "Features", "Scoring", "Realtime", "Case queue"]) {
      expect(screen.getByText(new RegExp(`\\d\\. ${stage}`))).toBeInTheDocument();
    }
    expect(screen.getByRole("heading", { name: /one payment, scored step by step/i })).toBeInTheDocument();
    expect(screen.getByText("DECLINE")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /twelve real-world upi fraud patterns/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Mule-ring layering" })).toBeInTheDocument();
    expect(screen.getByText(/is this real customer data/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /open the attack simulator/i })).toHaveAttribute("href", "/attacks");
  });

  it("starts Lenis and scroll-triggered GSAP, and tears both down on unmount", () => {
    setReducedMotion(false);
    const { unmount } = renderAbout();
    expect(lenis.ctor).toHaveBeenCalledTimes(1);
    expect(gsapMock.ticker.add).toHaveBeenCalledTimes(1);
    expect(gsapMock.context).toHaveBeenCalledTimes(1);
    expect(gsapMock.from).toHaveBeenCalled();
    unmount();
    expect(ctx.revert).toHaveBeenCalled();
    expect(gsapMock.ticker.remove).toHaveBeenCalledWith(gsapMock.ticker.add.mock.calls[0][0]);
    expect(lenis.destroy).toHaveBeenCalled();
  });

  it("skips smooth scrolling and GSAP entirely under prefers-reduced-motion", () => {
    setReducedMotion(true);
    renderAbout();
    expect(lenis.ctor).not.toHaveBeenCalled();
    expect(gsapMock.context).not.toHaveBeenCalled();
    expect(screen.getByText(/what the design guarantees/i)).toBeVisible();
  });
});
