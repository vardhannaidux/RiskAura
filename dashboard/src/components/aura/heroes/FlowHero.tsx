import { useRef } from "react";
import { gsap, useGsap } from "../useGsap";
import { AuraDefs } from "./Defs";

/** Payments streaming between accounts: dots travel the curves, coloured by the decision they get. */
export function FlowHero() {
  const ref = useRef<SVGSVGElement>(null);
  const paths = ["M20,40 C90,10 150,80 220,40", "M20,90 C90,60 150,130 220,90", "M20,140 C90,110 150,170 220,130"];
  useGsap(ref, (q) => {
    q(".dot").forEach((d, i) => {
      gsap.to(d, { motionPath: { path: q(".lane")[i % 3] as SVGPathElement, align: q(".lane")[i % 3] as SVGPathElement, alignOrigin: [0.5, 0.5] },
        duration: 2.6 + (i % 3) * 0.5, repeat: -1, ease: "none", delay: i * 0.45 });
    });
    gsap.to(q(".node"), { scale: 1.15, transformOrigin: "center", yoyo: true, repeat: -1, duration: 1.2, stagger: 0.2, ease: "sine.inOut" });
  });
  const colors = ["#34d399", "#34d399", "#fbbf24", "#34d399", "#fb7185", "#34d399", "#22d3ee", "#fbbf24", "#34d399"];
  return (
    <svg ref={ref} viewBox="0 0 240 180" className="h-full w-full" aria-hidden>
      <AuraDefs id="flow" />
      {paths.map((d, i) => <path key={i} className="lane" d={d} fill="none" stroke="url(#flow-a)" strokeOpacity="0.45" strokeWidth="1.5" strokeDasharray="3 5" />)}
      {[40, 90, 140].map((y, i) => <g key={i}>
        <circle className="node" cx="20" cy={y - (i === 2 ? 0 : 0)} r="9" fill="#1e1b4b" stroke="url(#flow-a)" strokeWidth="1.5" />
        <circle className="node" cx="220" cy={[40, 90, 130][i]} r="9" fill="#1e1b4b" stroke="url(#flow-a)" strokeWidth="1.5" />
        <text x="20" y={y + 3.5} textAnchor="middle" fontSize="9" fill="#c4b5fd">₹</text>
        <text x="220" y={[40, 90, 130][i] + 3.5} textAnchor="middle" fontSize="9" fill="#67e8f9">₹</text>
      </g>)}
      {colors.map((c, i) => <circle key={i} className="dot" r="3.2" fill={c} cx={20} cy={40}><title /></circle>)}
    </svg>
  );
}
