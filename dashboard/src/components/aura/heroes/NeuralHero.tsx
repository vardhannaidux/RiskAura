import { useRef } from "react";
import { gsap, useGsap } from "../useGsap";
import { AuraDefs } from "./Defs";

/** A small neural network with signals flowing layer to layer. */
export function NeuralHero() {
  const ref = useRef<SVGSVGElement>(null);
  const layers = [[40, 75, 110, 145], [55, 90, 125], [70, 110]];
  const xs = [45, 120, 195];
  useGsap(ref, (q) => {
    gsap.fromTo(q(".edge"), { strokeDashoffset: 40 }, { strokeDashoffset: 0, duration: 1.4, repeat: -1, ease: "none", stagger: { each: 0.05, from: "random" } });
    gsap.to(q(".neuron"), { scale: 1.35, transformOrigin: "center", duration: 0.5, yoyo: true, repeat: -1, stagger: { each: 0.12, from: "start" }, ease: "sine.inOut" });
  });
  return (
    <svg ref={ref} viewBox="0 0 240 180" className="h-full w-full" aria-hidden>
      <AuraDefs id="nn" />
      <circle cx="120" cy="92" r="75" fill="url(#nn-glow)" />
      {layers.slice(0, -1).flatMap((ys, l) => ys.flatMap((y1) => layers[l + 1].map((y2) => (
        <line key={`${l}-${y1}-${y2}`} className="edge" x1={xs[l]} y1={y1} x2={xs[l + 1]} y2={y2} stroke="url(#nn-a)" strokeOpacity="0.55" strokeWidth="1.2" strokeDasharray="6 4" />
      ))))}
      {layers.map((ys, l) => ys.map((y) => (
        <circle key={`${l}-${y}`} className="neuron" cx={xs[l]} cy={y} r={l === 2 ? 9 : 7} fill={l === 2 ? (y < 90 ? "#34d399" : "#fb7185") : "#1e1b4b"} stroke="url(#nn-a)" strokeWidth="2" />
      )))}
    </svg>
  );
}
