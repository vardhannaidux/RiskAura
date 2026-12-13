import { useRef } from "react";
import { gsap, useGsap } from "../useGsap";
import { AuraDefs } from "./Defs";

/** A server rack with blinking status lights and a heartbeat line drawing across it. */
export function PulseHero() {
  const ref = useRef<SVGSVGElement>(null);
  useGsap(ref, (q) => {
    const line = q(".ecg")[0] as SVGPathElement;
    const len = line.getTotalLength();
    gsap.fromTo(line, { strokeDasharray: len, strokeDashoffset: len }, { strokeDashoffset: 0, duration: 2.2, repeat: -1, ease: "none" });
    gsap.to(q(".led"), { opacity: 0.25, duration: 0.6, repeat: -1, yoyo: true, stagger: { each: 0.18, from: "random" } });
  });
  return (
    <svg ref={ref} viewBox="0 0 240 180" className="h-full w-full" aria-hidden>
      <AuraDefs id="pulse" />
      <circle cx="120" cy="80" r="70" fill="url(#pulse-glow)" />
      {[0, 1, 2].map((i) => (
        <g key={i} transform={`translate(70 ${40 + i * 30})`}>
          <rect width="100" height="22" rx="5" fill="#111633" stroke="url(#pulse-a)" strokeOpacity="0.7" />
          {[0, 1, 2].map((j) => <circle key={j} className="led" cx={12 + j * 10} cy="11" r="3" fill={j === 2 && i === 1 ? "#fbbf24" : "#34d399"} />)}
          <rect x="50" y="8" width="40" height="6" rx="3" fill="#312e81" />
        </g>
      ))}
      <path className="ecg" d="M10,150 L70,150 L82,130 L94,168 L106,120 L118,160 L130,150 L230,150" fill="none" stroke="#22d3ee" strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}
