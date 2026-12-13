import { zodResolver } from "@hookform/resolvers/zod";
import { motion } from "framer-motion";
import { Activity, Eye, EyeOff, Network, ShieldCheck, Zap } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/misc";
import { API_URL, login } from "@/lib/api";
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
  if (!next || !next.startsWith("/") || next.startsWith("//") || /[\\\u0000-\u001f]/.test(next)) return "/";
  return next;
}

export default function LoginPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const session = useAuthStore((s) => s.session);
  const reason = useAuthStore((s) => s.reason);
  const [show, setShow] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Form>({ resolver: zodResolver(schema) });
  const next = safeNext(params.get("next"));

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
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden overflow-hidden border-r border-border lg:block" aria-hidden>
        <div className="absolute inset-0 bg-[linear-gradient(hsl(var(--border)/0.5)_1px,transparent_1px),linear-gradient(90deg,hsl(var(--border)/0.5)_1px,transparent_1px)] bg-[size:40px_40px] [mask-image:radial-gradient(ellipse_at_center,black,transparent_75%)]" />
        <div className="relative flex h-full flex-col justify-between p-12">
          <div className="flex items-center gap-2">
            <span className="grid h-9 w-9 place-items-center rounded-lg bg-primary/15 text-primary"><ShieldCheck className="h-5 w-5" /></span>
            <span className="text-lg font-semibold">Risk Aura</span>
          </div>
          <div className="max-w-md space-y-6">
            <h2 className="text-3xl font-semibold leading-tight tracking-tight">
              Real-time UPI fraud and <span className="text-primary">mule-ring</span> intelligence.
            </h2>
            <ul className="space-y-3 text-sm text-muted-foreground">
              {[
                [Zap, "Every payment scored in milliseconds by rules, gradient boosting and anomaly models"],
                [Network, "Money flows and shared devices traced to surface whole mule rings"],
                [Activity, "Live decisions, alerts and analyst cases streamed over Kafka"],
              ].map(([Icon, text], i) => (
                <motion.li key={i} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.1 + i * 0.08, duration: 0.25 }}
                  className="flex items-start gap-3">
                  <Icon className="mt-0.5 h-4 w-4 shrink-0 text-primary" />{text as string}
                </motion.li>
              ))}
            </ul>
          </div>
          <p className="text-xs text-muted-foreground">Simulated data. No real customer information is used.</p>
        </div>
      </section>

      <main className="flex items-center justify-center p-6">
        <motion.form onSubmit={handleSubmit(onSubmit)} noValidate aria-label="Sign in"
          initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}
          className="glass w-full max-w-sm space-y-5 rounded-xl border border-border p-7 shadow-soft">
          <div className="space-y-1">
            <div className="mb-4 flex items-center gap-2 lg:hidden">
              <ShieldCheck className="h-5 w-5 text-primary" aria-hidden /><span className="font-semibold">Risk Aura</span>
            </div>
            <h1 className="text-xl font-semibold">Sign in</h1>
            <p className="text-sm text-muted-foreground">Fraud operations console</p>
          </div>
          {reason && REASON[reason] && <p role="status" className="rounded-md bg-warn/10 px-3 py-2 text-sm text-warn">{REASON[reason]}</p>}
          <div className="space-y-1.5">
            <label htmlFor="username" className="text-sm font-medium">Username</label>
            <Input id="username" autoComplete="username" autoFocus aria-invalid={!!errors.username}
              aria-describedby={errors.username ? "username-err" : undefined} {...register("username")} />
            {errors.username && <p id="username-err" className="text-xs text-danger">{errors.username.message}</p>}
          </div>
          <div className="space-y-1.5">
            <label htmlFor="password" className="text-sm font-medium">Password</label>
            <div className="relative">
              <Input id="password" type={show ? "text" : "password"} autoComplete="current-password" className="pr-10"
                aria-invalid={!!errors.password} aria-describedby={errors.password ? "password-err" : undefined} {...register("password")} />
              <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}
                className="absolute right-1 top-1 rounded-md p-1.5 text-muted-foreground hover:text-foreground">
                {show ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
              </button>
            </div>
            {errors.password && <p id="password-err" className="text-xs text-danger">{errors.password.message}</p>}
          </div>
          {serverError && <p role="alert" className="rounded-md bg-danger/10 px-3 py-2 text-sm text-danger">{serverError}</p>}
          <Button type="submit" className="w-full" disabled={isSubmitting}>{isSubmitting ? "Signing in…" : "Sign in"}</Button>
          {import.meta.env.DEV && (
            <p className="text-center text-xs text-muted-foreground">Local dev users: admin, analyst, viewer</p>
          )}
        </motion.form>
      </main>
    </div>
  );
}
