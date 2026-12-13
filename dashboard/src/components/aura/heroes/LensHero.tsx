import { useRef } from "react";
import { gsap, useGsap } from "../useGsap";
import { AuraDefs } from "./Defs";

/** An account at the centre of its links, with a magnifier gliding over the network. */
export function LensHero() {
  const ref = useRef<SVGSVGElement>(null);
  useGsap(ref, (q) => {
    gsap.to(q(".orbit"), { rotation: 360, transformOrigin: "120px 90px", duration: 26, repeat: -1, ease: "none" });
    gsap.to(q(".lens"), { motionPath: { path: "M150,60 C190,80 170,130 120,135 C70,140 60,90 95,62 C120,45 140,50 150,60" }, duration: 9, repeat: -1, ease: "sine.inOut" });
    gsap.to(q(".sat"), { opacity: 0.35, duration: 0.9, yoyo: true, repeat: -1, stagger: 0.3 });
  });
  const sats = [[60, 50], [185, 55], [200, 125], [55, 135], [120, 22], [120, 160]];
  return (
    <svg ref={ref} viewBox="0 0 240 180" className="h-full w-full" aria-hidden>
      <AuraDefs id="lens" />
      <circle cx="120" cy="90" r="60" fill="url(#lens-glow)" />
      <g className="orbit">
        {sats.map(([x, y], i) => <line key={`l${i}`} x1="120" y1="90" x2={x} y2={y} stroke="url(#lens-a)" strokeOpacity="0.5" />)}
        {sats.map(([x, y], i) => <circle key={i} className="sat" cx={x} cy={y} r={i === 2 ? 7 : 5} fill={i === 2 ? "#fb7185" : "#a78bfa"} />)}
      </g>
      <circle cx="120" cy="90" r="16" fill="#1e1b4b" stroke="url(#lens-a)" strokeWidth="2.5" />
      <circle cx="120" cy="85" r="5" fill="#c4b5fd" /><path d="M110,99 C112,91 128,91 130,99" fill="#c4b5fd" />
      <g className="lens" transform="translate(0 0)">
        <circle r="17" fill="#22d3ee" fillOpacity="0.08" stroke="#67e8f9" strokeWidth="3" />
        <line x1="12" y1="12" x2="26" y2="26" stroke="#67e8f9" strokeWidth="5" strokeLinecap="round" />
      </g>
    </svg>
  );
}
