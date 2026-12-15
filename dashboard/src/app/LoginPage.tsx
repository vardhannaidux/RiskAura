import { zodResolver } from "@hookform/resolvers/zod";
import { motion } from "framer-motion";
import { ArrowDown, ArrowUp, Eye, EyeOff, Lock } from "lucide-react";
import { Fragment, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { AuraLogo, AuraWordmark } from "@/components/aura/AuraLogo";
import { AuroraBackground } from "@/components/aura/AuroraBackground";
import { Scene } from "@/components/aura/Scene";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/misc";
import { StoryBody } from "@/features/story/StoryBody";
import { useStoryMotion } from "@/features/story/useStoryMotion";
import { API_URL, login } from "@/lib/api";
import { prefersReducedMotion } from "@/lib/motion";
import { useAuthStore } from "@/store/auth";

const schema = z.object({
  username: z.string().trim().min(1, "Enter your username").max(64),
  password: z.string().min(1, "Enter your password").max(256),
});
type Form = z.infer<typeof schema>;

const REASON: Record<string, string> = {
  expired: "Your session expired. Please sign in again.",
  unauthorized: "Your session is no longer valid. Please sign in again.",
};

/** Only same-app paths are allowed as a post-login destination (no open redirects). */
export function safeNext(next: string | null): string {
  // reject protocol-relative ("//x"), backslash ("/\\x" is treated as "//x" by browsers) and control characters
  // eslint-disable-next-line no-control-regex -- rejecting control characters is the point
  if (!next || !next.startsWith("/") || next.startsWith("//") || /[\\\u0000-\u001f]/.test(next)) return "/";
  return next;
}

const NAV = [["#why", "Why"], ["#journey", "Journey"], ["#decision", "Decisions"], ["#patterns", "Fraud patterns"], ["#faq", "FAQ"]] as const;
const HIGHLIGHTS = [["< 150 ms", "p99 scoring target"], ["6", "detection layers"], ["12", "fraud patterns"], ["100%", "explained decisions"]] as const;

/** Scroll to the sign-in form and put the cursor in it (Lenis-safe: plain scrollIntoView). */
function focusSignIn() {
  document.getElementById("signin")?.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "center" });
  window.setTimeout(() => document.getElementById("username")?.focus({ preventScroll: true }), 450);
}

/**
 * Public landing + sign-in. The hero holds the sign-in form over a 3D globe of India; below it the full
 * story of the platform (shared with the About page) unfolds with Lenis smooth scrolling and GSAP.
 */
export default function LoginPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const session = useAuthStore((s) => s.session);
  const reason = useAuthStore((s) => s.reason);
  const [show, setShow] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Form>({ resolver: zodResolver(schema) });
  const root = useRef<HTMLDivElement>(null);
  useStoryMotion(root);
  const next = safeNext(params.get("next"));
  const reduced = prefersReducedMotion();

  if (session) return <Navigate to={next} replace />;

  const onSubmit = async (f: Form) => {
    setServerError(null);
    try {
      await login(API_URL, f.username, f.password);
      navigate(next, { replace: true });
    } catch (e) {
      setServerError(e instanceof Error && e.message ? e.message : "Sign-in failed");
    }
  };

  const title = ["Stop", "UPI", "fraud", "before", "the", "money", "moves."];

  return (
    <div className="relative min-h-screen">
      <AuroraBackground />

      {/* top bar */}
      <header className="sticky top-0 z-30 border-b border-border/50 bg-background/40 backdrop-blur-2xl">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-6 px-4 md:px-8">
          <a href="#top" aria-label="Risk Aura home"><AuraWordmark size={32} animated /></a>
          <nav aria-label="Sections" className="ml-auto hidden items-center gap-1 lg:flex">
            {NAV.map(([href, label]) => (
              <a key={href} href={href} className="rounded-full px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:bg-primary/10 hover:text-foreground">{label}</a>
            ))}
          </nav>
          <a href="#signin" onClick={(e) => { e.preventDefault(); focusSignIn(); }}
            className="bg-aurora ml-auto inline-flex h-9 items-center gap-1.5 rounded-full px-4 text-sm font-semibold text-background transition hover:brightness-110 lg:ml-2">
            <Lock className="h-3.5 w-3.5" aria-hidden /> Console login
          </a>
        </div>
      </header>

      <div ref={root} id="top" className="mx-auto max-w-7xl space-y-28 overflow-x-clip px-4 pb-20 md:px-8">
        {/* HERO: story on the left, sign-in floating over the globe on the right */}
        <section data-hero className="relative grid min-h-[calc(100vh-3.5rem)] items-center gap-10 py-10 lg:grid-cols-[1.1fr_1fr]">
          <div data-hero-inner className="relative z-10 space-y-7">
            <p data-hero-fade className="inline-flex items-center gap-2 rounded-full border border-primary/30 bg-primary/10 px-3 py-1 text-xs font-medium text-primary">
              <span className="h-1.5 w-1.5 rounded-full bg-secondary motion-safe:animate-pulse" /> Real-time UPI fraud &amp; mule-ring intelligence
            </p>
            <h1 className="text-4xl font-bold leading-[1.04] tracking-tight sm:text-5xl xl:text-[4.25rem]">
              {title.map((w, i) => (
                <Fragment key={w}>
                  <span className="inline-block overflow-hidden pb-1.5 align-bottom">
                    <span data-word className={i >= 5 ? "text-aurora inline-block" : "inline-block"}>{w}</span>
                  </span>
                  {i < title.length - 1 && " "}
                </Fragment>
              ))}
            </h1>
            <p data-hero-fade className="max-w-xl text-base text-muted-foreground md:text-lg">
              Risk Aura scores every payment in milliseconds with rules, machine learning and graph analytics,
              explains each decision, and traces stolen money through the mule accounts that move it.
            </p>
            <dl data-hero-fade className="grid max-w-xl grid-cols-2 gap-3 sm:grid-cols-4">
              {HIGHLIGHTS.map(([v, l]) => (
                <div key={l} className="rounded-2xl border border-border/60 bg-surface/40 p-3 backdrop-blur">
                  <dt className="sr-only">{l}</dt>
                  <dd className="text-aurora text-xl font-bold tabular">{v}</dd>
                  <dd className="text-2xs leading-snug text-muted-foreground">{l}</dd>
                </div>
              ))}
            </dl>
            <a data-hero-fade href="#why" className="inline-flex items-center gap-2 text-sm font-medium text-secondary hover:text-foreground">
              <ArrowDown className="h-4 w-4 motion-safe:animate-bounce" aria-hidden /> Explore how it works
            </a>
          </div>

          <div data-hero-logo className="relative mx-auto flex w-full max-w-[560px] flex-col items-center">
            <div aria-hidden className="relative h-[300px] w-full sm:h-[380px] lg:h-[440px] [mask-image:radial-gradient(ellipse_at_center,black_58%,transparent_80%)]">
              <Scene name="globe" className="h-full w-full" />
            </div>
            <motion.form id="signin" onSubmit={handleSubmit(onSubmit)} noValidate aria-label="Sign in"
              initial={reduced ? false : { opacity: 0, y: 18, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.5, delay: 0.2, ease: "easeOut" }}
              className="aura-border aura-glow relative -mt-24 w-full max-w-sm scroll-mt-24 space-y-4 rounded-3xl bg-card/60 p-7 backdrop-blur-2xl sm:-mt-28">
              <div className="space-y-1.5">
                <h2 className="text-2xl font-bold tracking-tight">Welcome back</h2>
                <p className="text-sm text-muted-foreground">Sign in to the fraud operations console</p>
              </div>
              {reason && REASON[reason] && <p role="status" className="rounded-lg bg-warn/10 px-3 py-2 text-sm text-warn">{REASON[reason]}</p>}
              <div className="space-y-1.5">
                <label htmlFor="username" className="text-sm font-medium">Username</label>
                <Input id="username" autoComplete="username" className="h-11 rounded-xl bg-background/50" aria-invalid={!!errors.username}
                  aria-describedby={errors.username ? "username-err" : undefined} {...register("username")} />
                {errors.username && <p id="username-err" className="text-xs text-danger">{errors.username.message}</p>}
              </div>
              <div className="space-y-1.5">
                <label htmlFor="password" className="text-sm font-medium">Password</label>
                <div className="relative">
                  <Input id="password" type={show ? "text" : "password"} autoComplete="current-password" className="h-11 rounded-xl bg-background/50 pr-11"
                    aria-invalid={!!errors.password} aria-describedby={errors.password ? "password-err" : undefined} {...register("password")} />
                  <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}
                    className="absolute right-1.5 top-1.5 rounded-md p-2 text-muted-foreground hover:text-foreground">
                    {show ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
                  </button>
                </div>
                {errors.password && <p id="password-err" className="text-xs text-danger">{errors.password.message}</p>}
              </div>
              {serverError && <p role="alert" className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger">{serverError}</p>}
              <Button type="submit" className="bg-aurora h-11 w-full rounded-xl text-[0.95rem] font-semibold text-background hover:opacity-90" disabled={isSubmitting}>
                {isSubmitting ? "Signing in…" : "Sign in"}
              </Button>
              <p className="text-center text-xs text-muted-foreground">
                {import.meta.env.DEV ? "Local dev users: admin, analyst, viewer" : "Demo access: ask the project owner for the viewer login"}
              </p>
            </motion.form>
          </div>
        </section>

        <StoryBody showTour={false} />

        {/* closing call to action */}
        <section data-cta className="aura-border aura-glow relative overflow-hidden rounded-3xl bg-card/50 px-6 py-16 text-center backdrop-blur-2xl">
          <div aria-hidden className="bg-aurora absolute -top-32 left-1/2 h-64 w-[36rem] -translate-x-1/2 rounded-full opacity-25 blur-3xl" />
          <div className="relative mx-auto flex max-w-xl flex-col items-center gap-5">
            <AuraLogo size={80} animated />
            <h2 className="text-3xl font-bold tracking-tight md:text-5xl">Ready to watch it <span className="text-aurora">catch fraud?</span></h2>
            <p className="text-muted-foreground">Sign in, open the Attack simulator, launch a scenario and see each payment scored, explained and queued live.</p>
            <a href="#signin" onClick={(e) => { e.preventDefault(); focusSignIn(); }}
              className="bg-aurora inline-flex h-11 items-center gap-2 rounded-full px-6 text-sm font-semibold text-background transition hover:brightness-110">
              <ArrowUp className="h-4 w-4" aria-hidden /> Go to the console login
            </a>
          </div>
        </section>

        <footer className="flex flex-col items-center justify-between gap-3 border-t border-border/50 pt-8 text-xs text-muted-foreground sm:flex-row">
          <AuraWordmark size={24} />
          <p>Simulated data only. No real customer information is used.</p>
        </footer>
      </div>
    </div>
  );
}
