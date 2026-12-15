import { Gauge, ShieldCheck, Sparkles, Workflow } from "lucide-react";
import type { ReactNode } from "react";
import { FlowHero } from "@/components/aura/heroes/FlowHero";
import { LensHero } from "@/components/aura/heroes/LensHero";
import { NeuralHero } from "@/components/aura/heroes/NeuralHero";
import { PulseHero } from "@/components/aura/heroes/PulseHero";
import { RadarHero } from "@/components/aura/heroes/RadarHero";
import { ShieldHero } from "@/components/aura/heroes/ShieldHero";
import { TiltCard } from "@/components/aura/TiltCard";
import { ScrollShowcase } from "./ScrollShowcase";
import { DecisionSection, FaqSection, PatternsSection, RolesAndTour, WhySection } from "./sections";

const STAGES = [
  { name: "Gateway", detail: "Authenticates the payment, applies rate limits and publishes it to Kafka." },
  { name: "Features", detail: "Rolling payer velocity, device and account history from Redis, keyed by payer." },
  { name: "Scoring", detail: "Rules first, then GBM, anomaly and graph models. Returns APPROVE, REVIEW or DECLINE with reason codes." },
  { name: "Realtime", detail: "Pushes decisions and alerts to this dashboard over a JWT-authenticated websocket." },
  { name: "Case queue", detail: "Uncertain decisions become cases, ranked by priority, and analyst labels flow back for retraining." },
];

const STATS = [
  { value: 150, prefix: "< ", suffix: " ms", label: "p99 scoring latency target" },
  { value: 6, suffix: "", label: "detection layers per payment" },
  { value: 12, suffix: "", label: "attack scenarios to replay" },
  { value: 100, suffix: "%", label: "decisions with reason codes" },
];

const ENGINE: { title: string; kicker: string; text: string; art: ReactNode }[] = [
  { kicker: "Layer 1", title: "Rules and velocity", text: "Editable rules (new-payee amount caps, PIN testing, SIM swap, impossible travel) and rolling 1-minute to 24-hour velocity per payer. Cheap, instant and always on, even if every model is down.", art: <FlowHero /> },
  { kicker: "Layers 2-4", title: "Machine learning", text: "Gradient boosting trained on labelled fraud, an isolation forest for the never-seen-before, and calibrated scores so 0.9 really means 90%.", art: <NeuralHero /> },
  { kicker: "Layer 5", title: "Mule-ring graph", text: "Money flows and shared devices are linked into communities. Accounts that receive from many and pay out fast light up as rings, ranked by PageRank.", art: <LensHero /> },
  { kicker: "Analysts", title: "Cases that explain themselves", text: "Every REVIEW becomes a case with the reasons, the account history and the ring around it. Labels go straight back into retraining.", art: <ShieldHero /> },
  { kicker: "Red team", title: "Attack simulator", text: "Replay account takeover, SIM swap, mule layering and nine more scenarios against the live pipeline and watch each one get caught.", art: <RadarHero /> },
  { kicker: "Operations", title: "Observable end to end", text: "Health of every service, Kafka lag, latency percentiles and model drift (PSI), with chaos tests proving it degrades safely.", art: <PulseHero /> },
];

const PROPERTIES = [
  { icon: Sparkles, title: "Explainable", text: "Every decision carries reason codes and per-layer scores." },
  { icon: ShieldCheck, title: "Degrades safely", text: "If a model is down, rules keep scoring and the decision is flagged as degraded." },
  { icon: Gauge, title: "Measured", text: "PR curve, calibration and drift (PSI) are tracked on the Models page." },
];

const STACK = ["Kafka", "Redis", "PostgreSQL", "FastAPI", "XGBoost", "LightGBM", "Isolation Forest", "SHAP", "Label propagation", "PageRank",
  "WebSockets", "React", "TanStack", "three.js", "GSAP", "Lenis", "ECharts", "Cytoscape", "Mapbox", "Docker", "Prometheus", "Terraform"];

/** About page: what Risk Aura is and how a payment moves through it. Lenis smooth scroll + GSAP ScrollTrigger. */

/** Everything below a story page's hero: the shared explanation of what Risk Aura is and how it works. */
export function StoryBody({ showTour = true }: { showTour?: boolean }) {
  return (
    <>
      {/* STATS */}
      <section aria-label="Key numbers" className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {STATS.map((s) => (
          <TiltCard key={s.label} className="p-5 text-center">
            <div className="text-aurora text-2xl font-bold tabular md:text-4xl">
              {s.prefix}<span data-count={s.value}>{s.value}</span>{s.suffix}
            </div>
            <p className="mt-1 text-xs text-muted-foreground md:text-sm">{s.label}</p>
          </TiltCard>
        ))}
      </section>

      <WhySection />

      <ScrollShowcase />

      {/* PIPELINE */}
      <section className="grid gap-10 lg:grid-cols-[1fr_1.4fr]">
        <div className="lg:sticky lg:top-24 lg:self-start">
          <p className="text-2xs font-semibold uppercase tracking-[0.2em] text-secondary">The journey of one payment</p>
          <h2 className="mt-3 text-3xl font-bold tracking-tight md:text-4xl">How a payment moves through the system</h2>
          <p className="mt-4 text-muted-foreground">From the moment a UPI request lands to the moment an analyst sees it: five services, one Kafka backbone, usually well under a second end to end.</p>
        </div>
        <div data-pipeline className="relative pl-10">
          <div aria-hidden className="absolute bottom-2 left-[13px] top-2 w-0.5 rounded-full bg-border" />
          <div aria-hidden data-line className="absolute bottom-2 left-[13px] top-2 w-0.5 origin-top rounded-full bg-gradient-to-b from-primary via-secondary to-accent" />
          <div aria-hidden className="absolute bottom-2 left-[6px] top-2">
            <span data-packet className="absolute -ml-px block h-4 w-4 -translate-y-1/2 rounded-full bg-secondary shadow-[0_0_20px_4px_hsl(var(--secondary)/0.7)]" />
          </div>
          <ol className="space-y-5">
            {STAGES.map((s, i) => (
              <li key={s.name} data-stage
                className="group aura-border relative rounded-2xl bg-card/45 p-5 backdrop-blur-xl transition-[box-shadow,transform] duration-500 [&.is-active]:translate-x-1 [&.is-active]:shadow-[0_0_40px_-12px_hsl(var(--primary)/0.8)]">
                <span aria-hidden className="absolute -left-[38px] top-6 grid h-6 w-6 place-items-center rounded-full border border-border bg-background text-2xs font-bold text-muted-foreground transition-colors duration-500 group-[.is-active]:border-secondary group-[.is-active]:text-secondary">{i + 1}</span>
                <div className="flex items-center gap-2 text-base font-semibold">
                  <Workflow className="h-4 w-4 text-primary" aria-hidden />
                  <span>{i + 1}. {s.name}</span>
                </div>
                <p className="mt-1.5 text-sm text-muted-foreground">{s.detail}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <DecisionSection />

      {/* ENGINE */}
      <section className="space-y-6">
        <div className="mx-auto max-w-2xl text-center">
          <p className="text-2xs font-semibold uppercase tracking-[0.2em] text-secondary">Inside the engine</p>
          <h2 className="mt-3 text-3xl font-bold tracking-tight md:text-4xl">Six layers, one decision</h2>
        </div>
        <div className="space-y-20 pt-6 md:space-y-28">
          {ENGINE.map((e, i) => (
            <article key={e.title} data-row className="grid items-center gap-8 md:grid-cols-2 md:gap-14">
              <div data-frame className={`aura-border relative aspect-[4/3] overflow-hidden rounded-[20px] bg-card/40 backdrop-blur-xl ${i % 2 ? "md:order-2" : ""}`}>
                <div aria-hidden className="absolute inset-0 bg-[radial-gradient(circle_at_50%_40%,hsl(var(--primary)/0.25),transparent_65%)]" />
                <div aria-hidden className="absolute inset-0 bg-[linear-gradient(to_right,hsl(var(--border)/0.35)_1px,transparent_1px),linear-gradient(to_bottom,hsl(var(--border)/0.35)_1px,transparent_1px)] bg-[size:32px_32px] [mask-image:radial-gradient(circle,black,transparent_75%)]" />
                <div data-art className="absolute inset-[8%]">{e.art}</div>
              </div>
              <div className="space-y-3">
                <p data-copy className="text-2xs font-semibold uppercase tracking-[0.2em] text-secondary">{e.kicker}</p>
                <h3 data-copy className="text-2xl font-bold tracking-tight md:text-3xl">{e.title}</h3>
                <p data-copy className="text-muted-foreground md:text-lg">{e.text}</p>
              </div>
            </article>
          ))}
        </div>
      </section>

      <PatternsSection />

      {/* GUARANTEES */}
      <section data-guarantees className="space-y-6">
        <h2 className="text-center text-3xl font-bold tracking-tight">What the design guarantees</h2>
        <ul className="grid gap-4 md:grid-cols-3">
          {PROPERTIES.map(({ icon: Icon, title, text }) => (
            <li key={title} data-reveal>
              <TiltCard className="h-full p-6">
                <span className="bg-aurora grid h-10 w-10 place-items-center rounded-xl text-background"><Icon className="h-5 w-5" aria-hidden /></span>
                <h3 className="mt-4 font-semibold">{title}</h3>
                <p className="mt-1 text-sm text-muted-foreground">{text}</p>
              </TiltCard>
            </li>
          ))}
        </ul>
      </section>

      <RolesAndTour showTour={showTour} />

      <FaqSection />

      {/* STACK MARQUEE */}
      <section aria-label="Built with" className="relative overflow-hidden py-2 [mask-image:linear-gradient(to_right,transparent,black_12%,black_88%,transparent)]">
        {[0, 1].map((row) => (
          <div key={row} className={`flex w-max gap-3 py-1.5 ${row ? "motion-safe:animate-[marquee-rev_46s_linear_infinite]" : "motion-safe:animate-[marquee_40s_linear_infinite]"}`}>
            {[...STACK, ...STACK].map((t, i) => (
              <span key={i} aria-hidden={i >= STACK.length} className="rounded-full border border-border/70 bg-surface/50 px-4 py-1.5 text-sm text-muted-foreground backdrop-blur">{t}</span>
            ))}
          </div>
        ))}
      </section>
    </>
  );
}
