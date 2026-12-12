import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useLayoutEffect, useRef } from "react";
import { prefersReducedMotion } from "@/lib/motion";

gsap.registerPlugin(ScrollTrigger);

const STAGES = [
  { name: "Gateway", detail: "Authenticates the payment, applies rate limits and publishes it to Kafka." },
  { name: "Features", detail: "Rolling payer velocity, device and account history from Redis, keyed by payer." },
  { name: "Scoring", detail: "Rules first, then GBM, anomaly and graph models. Returns APPROVE, REVIEW or DECLINE with reason codes." },
  { name: "Realtime", detail: "Pushes decisions and alerts to this dashboard over a JWT-authenticated websocket." },
  { name: "Case queue", detail: "Uncertain decisions become cases, ranked by priority, and analyst labels flow back for retraining." },
];

const PROPERTIES = [
  "Explainable: every decision carries reason codes and per-layer scores.",
  "Degrades safely: if a model is down, rules keep scoring and the decision is flagged as degraded.",
  "Measured: PR curve, calibration and drift (PSI) are tracked on the Models page.",
];

/** Landing page: what the system does and how a payment moves through it. Scroll-triggered GSAP reveals. */
export default function Overview() {
  const root = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    // Under reduced motion the page is simply static: no tweens, everything visible.
    if (!root.current || prefersReducedMotion()) return;
    const ctx = gsap.context(() => {
      gsap.from("[data-reveal]", {
        opacity: 0,
        y: 12,
        duration: 0.25,
        ease: "power1.out",
        stagger: 0.05,
        scrollTrigger: { trigger: root.current, start: "top 85%", once: true },
      });
      gsap.from("[data-stage]", {
        opacity: 0,
        x: -12,
        duration: 0.25,
        ease: "power1.out",
        stagger: 0.05,
        scrollTrigger: { trigger: "[data-pipeline]", start: "top 80%", once: true },
      });
    }, root);
    return () => ctx.revert();
  }, []);

  return (
    <div ref={root} className="mx-auto max-w-3xl space-y-12">
      <section data-reveal className="space-y-4">
        <h1 className="text-3xl font-semibold">Real-time UPI fraud detection</h1>
        <p className="text-muted-foreground">
          Risk Aura scores every payment in a few milliseconds, explains its decision and sends the uncertain
          ones to analysts. It is built from independent services connected by Kafka, so each part can be
          scaled, replaced or switched off on its own.
        </p>
      </section>

      <section data-pipeline className="space-y-4">
        <h2 data-reveal className="text-xl font-semibold">How a payment moves through the system</h2>
        <ol className="space-y-3">
          {STAGES.map((s, i) => (
            <li key={s.name} data-stage className="rounded-lg border border-border p-4">
              <div className="text-sm font-medium">
                {i + 1}. {s.name}
              </div>
              <p className="text-sm text-muted-foreground">{s.detail}</p>
            </li>
          ))}
        </ol>
      </section>

      <section data-reveal className="space-y-3">
        <h2 className="text-xl font-semibold">What the design guarantees</h2>
        <ul className="list-disc space-y-2 pl-5 text-sm">
          {PROPERTIES.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      </section>
    </div>
  );
}
