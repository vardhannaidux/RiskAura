import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { Scene, type SceneName } from "@/components/aura/Scene";
import { prefersReducedMotion } from "@/lib/motion";
import { cn } from "@/lib/utils";

const CHAPTERS: { scene: SceneName; kicker: string; title: string; text: string; points: string[] }[] = [
  {
    scene: "globe", kicker: "01 · Ingest", title: "Every UPI payment, from every city",
    text: "Payments stream in from across India through the gateway. Each one is authenticated, rate-limited and published to Kafka within milliseconds.",
    points: ["JWT-authenticated gateway", "Kafka backbone, replayable", "Back-pressure answers 503, never drops"],
  },
  {
    scene: "aura", kicker: "02 · Score", title: "Judged in milliseconds",
    text: "Features are pulled from Redis and six detection layers score the payment: rules, gradient boosting, an anomaly model and the graph. The aura pulses with every decision.",
    points: ["p99 target under 150 ms", "Calibrated risk from 0 to 1", "Reason codes on every decision"],
  },
  {
    scene: "constellation", kicker: "03 · Connect", title: "Linked into mule rings",
    text: "Money flows and shared devices join accounts into a graph. Communities that receive from many and pay out fast light up as rings, with their hubs in rose.",
    points: ["Label propagation communities", "PageRank finds the hubs", "Rings ranked by money moved"],
  },
];

// An illustrative ring for the constellation: two hubs (rose), mules around them, layered pass-through.
const DEMO = (() => {
  const nodes = Array.from({ length: 30 }, (_, i) => ({ id: `a${i}`, weight: i < 2 ? 1 : 0.2 + ((i * 37) % 50) / 100, hot: i < 2 }));
  const edges: { source: string; target: string }[] = [];
  for (let i = 2; i < 30; i++) {
    edges.push({ source: `a${i}`, target: `a${i % 2}` });
    if (i > 5 && i % 3 === 0) edges.push({ source: `a${i}`, target: `a${i - 3}` });
  }
  edges.push({ source: "a0", target: "a1" });
  return { nodes, edges };
})();

/**
 * A pinned, scroll-driven 3D story: the section is three screens tall, its stage sticks to the viewport and
 * the chapter (and its three.js scene) changes as the reader scrolls through it. Only the active scene is
 * mounted, so there is one WebGL context at a time. Works with Lenis, which scrolls the window natively.
 */
export function ScrollShowcase() {
  const ref = useRef<HTMLElement>(null);
  const [active, setActive] = useState(0);
  const [progress, setProgress] = useState(0);
  const reduced = prefersReducedMotion();

  useEffect(() => {
    let frame = 0;
    const update = () => {
      frame = 0;
      const el = ref.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const span = r.height - window.innerHeight;
      const p = span > 0 ? Math.min(1, Math.max(0, -r.top / span)) : 0;
      setProgress(p);
      setActive(Math.min(CHAPTERS.length - 1, Math.floor(p * CHAPTERS.length)));
    };
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(update); };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (frame) cancelAnimationFrame(frame);
    };
  }, []);

  const c = CHAPTERS[active];
  return (
    <section ref={ref} id="journey" aria-label="The journey, in 3D" className="relative h-[300vh] scroll-mt-20">
      <div className="sticky top-14 flex h-[calc(100vh-3.5rem)] items-center">
        <div className="aura-border relative grid h-[min(86%,640px)] w-full overflow-hidden rounded-3xl bg-card/30 backdrop-blur-xl grid-rows-[auto_minmax(0,1fr)] md:grid-cols-[1fr_1.15fr] md:grid-rows-1">
          <div aria-hidden className="absolute inset-0 bg-[radial-gradient(40rem_24rem_at_75%_50%,hsl(var(--primary)/0.22),transparent_65%),radial-gradient(30rem_20rem_at_0%_100%,hsl(var(--accent)/0.12),transparent_60%)]" />
          {/* copy */}
          <div className="relative z-10 flex flex-col justify-center gap-3 p-5 md:gap-5 md:p-10">
            <ol className="flex gap-2" aria-label="Chapters">
              {CHAPTERS.map((ch, i) => (
                <li key={ch.kicker} aria-current={i === active ? "step" : undefined}
                  className={cn("h-1.5 rounded-full transition-all duration-500", i === active ? "w-10 bg-aurora" : "w-4 bg-muted")}>
                  <span className="sr-only">{ch.title}</span>
                </li>
              ))}
            </ol>
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={active} initial={reduced ? false : { opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }}
                exit={reduced ? undefined : { opacity: 0, y: -24 }} transition={{ duration: 0.45, ease: "easeOut" }} className="space-y-4">
                <p className="text-2xs font-semibold uppercase tracking-[0.2em] text-secondary">{c.kicker}</p>
                <h3 className="text-2xl font-bold leading-tight tracking-tight md:text-[2.6rem]">{c.title}</h3>
                <p className="text-sm text-muted-foreground md:text-lg">{c.text}</p>
                <ul className="hidden space-y-2 pt-1 sm:block">
                  {c.points.map((p) => (
                    <li key={p} className="flex items-center gap-2.5 text-sm"><span className="h-1.5 w-1.5 rounded-full bg-secondary shadow-[0_0_10px_hsl(var(--secondary))]" />{p}</li>
                  ))}
                </ul>
              </motion.div>
            </AnimatePresence>
            <p className="hidden text-xs text-muted-foreground md:block">Scroll to move through the journey</p>
          </div>
          {/* 3D stage */}
          <div className="relative min-h-[220px]">
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={c.scene} className="absolute inset-0" initial={reduced ? false : { opacity: 0, scale: 0.9 }}
                animate={{ opacity: 1, scale: 1 }} exit={reduced ? undefined : { opacity: 0, scale: 1.08 }} transition={{ duration: 0.6, ease: "easeOut" }}>
                <Scene name={c.scene} className="h-full w-full" energy={0.7} nodes={DEMO.nodes} edges={DEMO.edges} />
              </motion.div>
            </AnimatePresence>
          </div>
          {/* progress */}
          <div aria-hidden className="absolute inset-x-0 bottom-0 h-0.5 bg-border/40">
            <div className="bg-aurora h-full origin-left" style={{ transform: `scaleX(${progress})` }} />
          </div>
        </div>
      </div>
    </section>
  );
}
