import { type ReactNode, useRef } from "react";
import { gsap, useGsap } from "./useGsap";

/** Staggered entrance for a page's sections (GSAP). Content is in the DOM and readable from the start;
 *  only opacity/position animate, for 0.45 s, and nothing runs under reduced motion. */
export function Reveal({ children, routeKey }: { children: ReactNode; routeKey: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useGsap(ref, () => {
    const page = ref.current?.firstElementChild;
    if (!page) return;
    gsap.from(Array.from(page.children), { y: 18, opacity: 0, duration: 0.45, ease: "power3.out", stagger: 0.06, clearProps: "transform,opacity" });
  }, [routeKey]);
  return <div ref={ref}>{children}</div>;
}
