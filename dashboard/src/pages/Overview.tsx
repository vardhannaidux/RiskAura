import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { ArrowRight, Gauge, ShieldCheck, Sparkles, Swords, Workflow } from "lucide-react";
import { Fragment, type ReactNode, useLayoutEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { AuraLogo } from "@/components/aura/AuraLogo";
import { FlowHero } from "@/components/aura/heroes/FlowHero";
import { LensHero } from "@/components/aura/heroes/LensHero";
import { NeuralHero } from "@/components/aura/heroes/NeuralHero";
import { PulseHero } from "@/components/aura/heroes/PulseHero";
import { RadarHero } from "@/components/aura/heroes/RadarHero";
import { ShieldHero } from "@/components/aura/heroes/ShieldHero";
import { Scene } from "@/components/aura/Scene";
import { TiltCard } from "@/components/aura/TiltCard";
import { prefersReducedMotion } from "@/lib/motion";
import { DecisionSection, FaqSection, PatternsSection, RolesAndTour, WhySection } from "./about/sections";

gsap.registerPlugin(ScrollTrigger);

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
export default function Overview() {
  const root = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    // Under reduced motion the page is simply static: no smooth scroll, no tweens, everything visible.
    if (!root.current || prefersReducedMotion()) return;

    window.scrollTo(0, 0);
    const lenis = new Lenis({ lerp: 0.09, smoothWheel: true });
    lenis.on("scroll", ScrollTrigger.update);
    const tick = (t: number) => lenis.raf(t * 1000);
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);

    const ctx = gsap.context(() => {
      // hero: words rise in, logo scales up, then the hero drifts and fades as you scroll away
      gsap.from("[data-word]", { yPercent: 110, opacity: 0, duration: 0.8, ease: "power4.out", stagger: 0.06 });
      gsap.from("[data-hero-fade]", { y: 16, opacity: 0, duration: 0.7, delay: 0.35, ease: "power3.out", stagger: 0.08 });
      gsap.from("[data-hero-logo]", { scale: 0.6, opacity: 0, rotate: -20, duration: 1.1, ease: "expo.out" });
      gsap.to("[data-hero-inner]", { yPercent: -18, opacity: 0.2, ease: "none", scrollTrigger: { trigger: "[data-hero]", start: "top top", end: "bottom top", scrub: true } });

      // stats count up once visible
      gsap.utils.toArray<HTMLElement>("[data-count]").forEach((el) => {
        const end = Number(el.dataset.count);
        const o = { v: 0 };
        gsap.to(o, { v: end, duration: 1.4, ease: "power2.out", onUpdate: () => { el.textContent = String(Math.round(o.v)); },
          scrollTrigger: { trigger: el, start: "top bottom", once: true } });
      });

      // pipeline: the line draws with scroll, a packet rides it and each stage lights up as it passes
      gsap.fromTo("[data-line]", { scaleY: 0 }, { scaleY: 1, ease: "none", scrollTrigger: { trigger: "[data-pipeline]", start: "top 65%", end: "bottom 60%", scrub: 0.6 } });
      gsap.fromTo("[data-packet]", { top: "0%" }, { top: "100%", ease: "none", scrollTrigger: { trigger: "[data-pipeline]", start: "top 65%", end: "bottom 60%", scrub: 0.6 } });
      gsap.utils.toArray<HTMLElement>("[data-stage]").forEach((el) => {
        gsap.from(el, { x: 40, opacity: 0, duration: 0.6, ease: "power3.out", scrollTrigger: { trigger: el, start: "top 82%", once: true } });
        ScrollTrigger.create({ trigger: el, start: "top 62%", end: "bottom 62%", toggleClass: { targets: el, className: "is-active" } });
      });

      // engine rows: the image frame unmasks, the illustration parallaxes inside it, copy slides in
      gsap.utils.toArray<HTMLElement>("[data-row]").forEach((row) => {
        const frame = row.querySelector("[data-frame]");
        const art = row.querySelector("[data-art]");
        const copy = row.querySelectorAll("[data-copy]");
        gsap.fromTo(frame, { clipPath: "inset(18% 18% 18% 18% round 28px)", scale: 0.92 },
          { clipPath: "inset(0% 0% 0% 0% round 20px)", scale: 1, ease: "power2.out", scrollTrigger: { trigger: row, start: "top 85%", end: "top 40%", scrub: 0.8 } });
        gsap.fromTo(art, { yPercent: 12, rotate: -3 }, { yPercent: -12, rotate: 3, ease: "none", scrollTrigger: { trigger: row, start: "top bottom", end: "bottom top", scrub: true } });
        gsap.from(copy, { y: 30, opacity: 0, duration: 0.7, ease: "power3.out", stagger: 0.08, scrollTrigger: { trigger: row, start: "top 75%", once: true } });
      });

      const rise = (sel: string, trigger: string, stagger = 0.06) =>
        gsap.from(sel, { y: 28, opacity: 0, duration: 0.65, ease: "power3.out", stagger, scrollTrigger: { trigger, start: "top 78%", once: true } });
      rise("[data-why-item]", "[data-why]", 0.1);
      rise("[data-pattern]", "[data-patterns]", 0.05);
      rise("[data-role]", "[data-roles]", 0.1);
      rise("[data-tour-item]", "[data-tour]", 0.04);
      rise("[data-faq-item]", "[data-faq]", 0.06);
      gsap.from("[data-bar]", { scaleX: 0, duration: 1.1, ease: "power3.out", stagger: 0.12, scrollTrigger: { trigger: "[data-decision]", start: "top 60%", once: true } });

      gsap.from("[data-reveal]", { y: 30, opacity: 0, duration: 0.7, ease: "power3.out", stagger: 0.1, scrollTrigger: { trigger: "[data-guarantees]", start: "top 80%", once: true } });
      gsap.from("[data-cta]", { scale: 0.94, opacity: 0, duration: 0.9, ease: "expo.out", scrollTrigger: { trigger: "[data-cta]", start: "top 85%", once: true } });
    }, root);

    const refresh = window.setTimeout(() => ScrollTrigger.refresh(), 600);
    return () => {
      window.clearTimeout(refresh);
      ctx.revert();
      gsap.ticker.remove(tick);
      lenis.destroy();
    };
  }, []);

  const title = ["Real-time", "UPI", "fraud", "detection"];

  return (
    <div ref={root} className="mx-auto max-w-6xl space-y-28 overflow-x-clip pb-16">
      {/* HERO */}
      <section data-hero className="relative -mt-2 flex min-h-[72vh] items-center overflow-hidden rounded-3xl">
        <div aria-hidden className="absolute inset-0 bg-[radial-gradient(50rem_26rem_at_75%_40%,hsl(var(--primary)/0.22),transparent_65%),radial-gradient(40rem_22rem_at_10%_90%,hsl(var(--secondary)/0.16),transparent_60%)]" />
        <div data-hero-inner className="relative grid w-full items-center gap-10 px-4 py-14 md:px-10 lg:grid-cols-[1.2fr_1fr]">
          <div className="space-y-6">
            <p data-hero-fade className="inline-flex items-center gap-2 rounded-full border border-primary/30 bg-primary/10 px-3 py-1 text-xs font-medium text-primary">
              <span className="h-1.5 w-1.5 rounded-full bg-secondary motion-safe:animate-pulse" /> About Risk Aura
            </p>
            <h1 className="text-4xl font-bold leading-[1.05] tracking-tight md:text-6xl">
              {title.map((w, i) => (
                <Fragment key={w}>
                  <span className="inline-block overflow-hidden pb-1 align-bottom">
                    <span data-word className={i >= 2 ? "text-aurora inline-block" : "inline-block"}>{w}</span>
                  </span>
                  {i < title.length - 1 && " "}
                </Fragment>
              ))}
            </h1>
            <p data-hero-fade className="max-w-xl text-base text-muted-foreground md:text-lg">
              Risk Aura scores every payment in a few milliseconds, explains its decision and sends the uncertain
              ones to analysts. It is built from independent services connected by Kafka, so each part can be
              scaled, replaced or switched off on its own.
            </p>
            <div data-hero-fade className="flex flex-wrap gap-3">
              <Link to="/" className="bg-aurora inline-flex h-11 items-center gap-2 rounded-full px-5 text-sm font-semibold text-background shadow-[0_10px_30px_-10px_hsl(var(--primary)/0.9)] transition hover:brightness-110">
                Open the control room <ArrowRight className="h-4 w-4" aria-hidden />
              </Link>
              <Link to="/attacks" className="inline-flex h-11 items-center gap-2 rounded-full border border-border bg-surface/50 px-5 text-sm font-medium backdrop-blur transition hover:border-primary/60">
                <Swords className="h-4 w-4 text-secondary" aria-hidden /> Launch an attack
              </Link>
            </div>
          </div>
          <div data-hero-logo className="relative mx-auto grid aspect-square w-full max-w-[420px] place-items-center">
            <Scene name="aura" className="absolute inset-0" energy={0.5} />
            <div className="relative grid place-items-center rounded-full bg-background/30 p-6 backdrop-blur-sm">
              <AuraLogo size={132} animated title="Risk Aura logo" />
            </div>
          </div>
        </div>
      </section>

      {/* STATS */}
      <section aria-label="Key numbers" className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {STATS.map((s) => (
          <TiltCard key={s.label} className="p-5 text-center">
            <div className="text-aurora text-3xl font-bold tabular md:text-4xl">
              {s.prefix}<span data-count={s.value}>{s.value}</span>{s.suffix}
            </div>
            <p className="mt-1 text-xs text-muted-foreground md:text-sm">{s.label}</p>
          </TiltCard>
        ))}
      </section>

      <WhySection />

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

      <RolesAndTour />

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

      {/* CTA */}
      <section data-cta className="aura-border aura-glow relative overflow-hidden rounded-3xl bg-card/50 px-6 py-14 text-center backdrop-blur-2xl">
        <div aria-hidden className="bg-aurora absolute -top-32 left-1/2 h-64 w-[36rem] -translate-x-1/2 rounded-full opacity-25 blur-3xl" />
        <div className="relative mx-auto flex max-w-xl flex-col items-center gap-5">
          <AuraLogo size={72} animated />
          <h2 className="text-3xl font-bold tracking-tight md:text-4xl">See it catch fraud <span className="text-aurora">live</span></h2>
          <p className="text-muted-foreground">Launch a scenario and watch every injected payment get scored, explained and queued in under a second.</p>
          <Link to="/attacks" className="bg-aurora inline-flex h-11 items-center gap-2 rounded-full px-6 text-sm font-semibold text-background transition hover:brightness-110">
            Open the attack simulator <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        </div>
      </section>
    </div>
  );
}
