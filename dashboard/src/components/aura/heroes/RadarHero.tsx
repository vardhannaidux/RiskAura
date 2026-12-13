import { useRef } from "react";
import { gsap, useGsap } from "../useGsap";
import { AuraDefs } from "./Defs";

/** A radar sweep that lights up blips as it passes: attacks being picked up. */
export function RadarHero() {
  const ref = useRef<SVGSVGElement>(null);
  useGsap(ref, (q) => {
    gsap.to(q(".sweep"), { rotation: 360, transformOrigin: "120px 90px", duration: 3.2, repeat: -1, ease: "none" });
    q(".blip").forEach((b, i) => {
      gsap.fromTo(b, { opacity: 0, scale: 0.4, transformOrigin: "center" }, { opacity: 1, scale: 1, duration: 0.25, repeat: -1, repeatDelay: 2.95, delay: (i * 0.9) % 3.2, yoyo: false });
    });
    gsap.to(q(".ping"), { attr: { r: 26 }, opacity: 0, duration: 1.6, repeat: -1, ease: "power1.out", stagger: 0.8 });
  });
  const blips = [[150, 60, "#fb7185"], [95, 120, "#fbbf24"], [165, 115, "#fb7185"], [85, 65, "#22d3ee"]];
  return (
    <svg ref={ref} viewBox="0 0 240 180" className="h-full w-full" aria-hidden>
      <AuraDefs id="radar" />
      <defs>
        <linearGradient id="radar-sweep" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#22d3ee" stopOpacity="0" /><stop offset="1" stopColor="#22d3ee" stopOpacity="0.55" /></linearGradient>
      </defs>
      {[25, 45, 65, 80].map((r) => <circle key={r} cx="120" cy="90" r={r} fill="none" stroke="url(#radar-a)" strokeOpacity="0.35" />)}
      <line x1="40" y1="90" x2="200" y2="90" stroke="#4c1d95" /><line x1="120" y1="10" x2="120" y2="170" stroke="#4c1d95" />
      <path className="sweep" d="M120,90 L200,90 A80,80 0 0,0 176,33 Z" fill="url(#radar-sweep)" />
      {blips.map(([x, y, c], i) => <g key={i}>
        <circle className="ping" cx={x as number} cy={y as number} r="4" fill="none" stroke={c as string} strokeWidth="1.5" />
        <circle className="blip" cx={x as number} cy={y as number} r="4.5" fill={c as string} />
      </g>)}
      <circle cx="120" cy="90" r="4" fill="#a78bfa" />
    </svg>
  );
}
