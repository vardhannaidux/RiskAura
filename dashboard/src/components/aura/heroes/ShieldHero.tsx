import { useRef } from "react";
import { gsap, useGsap } from "../useGsap";
import { AuraDefs } from "./Defs";

/** A shield being scanned: a light bar sweeps it, then a check mark draws in. */
export function ShieldHero() {
  const ref = useRef<SVGSVGElement>(null);
  useGsap(ref, (q) => {
    const tl = gsap.timeline({ repeat: -1, repeatDelay: 0.6 });
    const check = q(".check")[0] as SVGPathElement;
    const len = check.getTotalLength();
    tl.fromTo(q(".scan"), { attr: { y: 30 } }, { attr: { y: 145 }, duration: 1.4, ease: "power1.inOut" })
      .fromTo(check, { strokeDasharray: len, strokeDashoffset: len }, { strokeDashoffset: 0, duration: 0.5 })
      .to(q(".halo"), { scale: 1.12, opacity: 0, transformOrigin: "center", duration: 0.8 }, "<")
      .set(q(".halo"), { scale: 1, opacity: 0.6 })
      .to(check, { opacity: 0, duration: 0.3, delay: 0.8 }).set(check, { opacity: 1 });
  });
  return (
    <svg ref={ref} viewBox="0 0 240 180" className="h-full w-full" aria-hidden>
      <AuraDefs id="shield" />
      <clipPath id="shield-clip"><path d="M120,22 L175,42 L175,92 C175,126 150,148 120,160 C90,148 65,126 65,92 L65,42 Z" /></clipPath>
      <circle cx="120" cy="90" r="78" fill="url(#shield-glow)" />
      <path className="halo" d="M120,22 L175,42 L175,92 C175,126 150,148 120,160 C90,148 65,126 65,92 L65,42 Z" fill="none" stroke="#a78bfa" strokeWidth="2" opacity="0.6" />
      <path d="M120,22 L175,42 L175,92 C175,126 150,148 120,160 C90,148 65,126 65,92 L65,42 Z" fill="#141a3d" stroke="url(#shield-a)" strokeWidth="2.5" />
      <g clipPath="url(#shield-clip)"><rect className="scan" x="60" y="30" width="120" height="10" fill="#22d3ee" opacity="0.35" filter="url(#shield-blur)" /></g>
      <path className="check" d="M97,92 L113,108 L145,74" fill="none" stroke="#34d399" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
