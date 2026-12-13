import { zodResolver } from "@hookform/resolvers/zod";
import { motion } from "framer-motion";
import { Activity, Eye, EyeOff, Network, Zap } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { AuraWordmark } from "@/components/aura/AuraLogo";
import { AuroraBackground } from "@/components/aura/AuroraBackground";
import { Scene } from "@/components/aura/Scene";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/misc";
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

const FEATURES = [
  [Zap, "Scored in milliseconds", "Rules, gradient boosting and anomaly models on every UPI payment"],
  [Network, "Mule rings, not just payments", "Money flows and shared devices traced into whole networks"],
  [Activity, "Live, end to end", "Kafka to dashboard in under a second, with reasons for every flag"],
] as const;

export default function LoginPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const session = useAuthStore((s) => s.session);
  const reason = useAuthStore((s) => s.reason);
  const [show, setShow] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Form>({ resolver: zodResolver(schema) });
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

  return (
    <div className="relative grid min-h-screen overflow-hidden lg:grid-cols-[1.15fr_1fr]">
      <AuroraBackground />
      <section className="relative hidden flex-col justify-between p-10 lg:flex xl:p-14" aria-label="About Risk Aura">
        <div className="text-xl"><AuraWordmark size={44} animated sub="UPI fraud intelligence" /></div>
        <div className="relative -mx-6 h-[min(54vh,480px)] [mask-image:radial-gradient(ellipse_at_center,black_62%,transparent_82%)]">
          <Scene name="globe" className="absolute inset-0" />
        </div>
        <div className="max-w-xl space-y-6">
          <h2 className="text-[2.1rem] font-bold leading-[1.15] tracking-tight">
            Real-time UPI fraud and <span className="text-aurora">mule-ring</span> intelligence.
          </h2>
          <ul className="grid gap-3 sm:grid-cols-3">
            {FEATURES.map(([Icon, title, text], i) => (
              <motion.li key={title} initial={reduced ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 + i * 0.1, duration: 0.35 }}
                className="aura-border rounded-xl bg-card/40 p-3.5 backdrop-blur-xl">
                <Icon className="h-4 w-4 text-secondary" aria-hidden />
                <p className="mt-2 text-sm font-semibold">{title}</p>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{text}</p>
              </motion.li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">Simulated data. No real customer information is used.</p>
        </div>
      </section>

      <main className="relative flex items-center justify-center p-6">
        <motion.form onSubmit={handleSubmit(onSubmit)} noValidate aria-label="Sign in"
          initial={reduced ? false : { opacity: 0, y: 14, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.4, ease: "easeOut" }}
          className="aura-border aura-glow w-full max-w-sm space-y-5 rounded-2xl bg-card/50 p-8 backdrop-blur-2xl">
          <div className="space-y-1.5">
            <div className="mb-5 lg:hidden"><AuraWordmark size={36} animated /></div>
            <h1 className="text-2xl font-bold tracking-tight">Welcome back</h1>
            <p className="text-sm text-muted-foreground">Sign in to the fraud operations console</p>
          </div>
          {reason && REASON[reason] && <p role="status" className="rounded-lg bg-warn/10 px-3 py-2 text-sm text-warn">{REASON[reason]}</p>}
          <div className="space-y-1.5">
            <label htmlFor="username" className="text-sm font-medium">Username</label>
            <Input id="username" autoComplete="username" autoFocus className="h-11 rounded-lg bg-background/50" aria-invalid={!!errors.username}
              aria-describedby={errors.username ? "username-err" : undefined} {...register("username")} />
            {errors.username && <p id="username-err" className="text-xs text-danger">{errors.username.message}</p>}
          </div>
          <div className="space-y-1.5">
            <label htmlFor="password" className="text-sm font-medium">Password</label>
            <div className="relative">
              <Input id="password" type={show ? "text" : "password"} autoComplete="current-password" className="h-11 rounded-lg bg-background/50 pr-11"
                aria-invalid={!!errors.password} aria-describedby={errors.password ? "password-err" : undefined} {...register("password")} />
              <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}
                className="absolute right-1.5 top-1.5 rounded-md p-2 text-muted-foreground hover:text-foreground">
                {show ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
              </button>
            </div>
            {errors.password && <p id="password-err" className="text-xs text-danger">{errors.password.message}</p>}
          </div>
          {serverError && <p role="alert" className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger">{serverError}</p>}
          <Button type="submit" className="bg-aurora h-11 w-full rounded-lg text-[0.95rem] font-semibold text-background hover:opacity-90" disabled={isSubmitting}>
            {isSubmitting ? "Signing in…" : "Sign in"}
          </Button>
          {import.meta.env.DEV && <p className="text-center text-xs text-muted-foreground">Local dev users: admin, analyst, viewer</p>}
        </motion.form>
      </main>
    </div>
  );
}
