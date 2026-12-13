import gsap from "gsap";
import { useEffect, useRef } from "react";
import { prefersReducedMotion } from "@/lib/motion";

/**
 * A number that eases from its previous value to the new one (GSAP, 400 ms). The real value is rendered
 * immediately on first paint and announced to screen readers as-is; only the visual digits tween.
 */
export function CountUp({ value, format, className }: { value: number; format: (v: number) => string; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const prev = useRef(value);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const from = prev.current;
    prev.current = value;
    if (from === value || prefersReducedMotion() || document.documentElement.dataset.motion === "reduced") {
      el.textContent = format(value);
      return;
    }
    const o = { v: from };
    const tween = gsap.to(o, { v: value, duration: 0.4, ease: "power2.out", onUpdate: () => { el.textContent = format(o.v); } });
    return () => { tween.kill(); el.textContent = format(value); };
  }, [value, format]);
  return (
    <span className={className}>
      <span ref={ref} aria-hidden>{format(value)}</span>
      <span className="sr-only">{format(value)}</span>
    </span>
  );
}
