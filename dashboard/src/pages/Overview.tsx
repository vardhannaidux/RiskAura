import { ArrowRight, Swords } from "lucide-react";
import { Fragment, useRef } from "react";
import { Link } from "react-router-dom";
import { AuraLogo } from "@/components/aura/AuraLogo";
import { Scene } from "@/components/aura/Scene";
import { StoryBody } from "@/features/story/StoryBody";
import { useStoryMotion } from "@/features/story/useStoryMotion";

/** About page: what Risk Aura is and how a payment moves through it. Lenis smooth scroll + GSAP ScrollTrigger. */
export default function Overview() {
  const root = useRef<HTMLDivElement>(null);
  useStoryMotion(root);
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

      <StoryBody />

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
