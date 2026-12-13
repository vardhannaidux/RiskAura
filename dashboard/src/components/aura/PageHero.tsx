import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { prefersReducedMotion } from "@/lib/motion";

/**
 * Page banner: eyebrow, aurora-gradient title, one-line purpose, actions; an animated illustration or 3D
 * scene on the right (hidden on narrow screens so data comes first).
 */
export function PageHero({ eyebrow, title, description, actions, meta, art }: {
  eyebrow: string; title: string; description?: ReactNode; actions?: ReactNode; meta?: ReactNode; art?: ReactNode;
}) {
  const reduced = prefersReducedMotion();
  return (
    <motion.section initial={reduced ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4, ease: "easeOut" }}
      className="aura-border relative overflow-hidden rounded-2xl bg-card/40 shadow-soft backdrop-blur-xl">
      <div aria-hidden className="absolute inset-0 bg-[radial-gradient(40rem_16rem_at_85%_50%,hsl(var(--primary)/0.18),transparent_60%),radial-gradient(30rem_12rem_at_10%_120%,hsl(var(--secondary)/0.12),transparent_60%)]" />
      <div className="relative grid items-center gap-4 p-5 md:grid-cols-[1fr_auto] md:p-7">
        <div className="min-w-0 space-y-2">
          <p className="text-2xs font-semibold uppercase tracking-[0.18em] text-secondary">{eyebrow}</p>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-aurora text-2xl font-bold tracking-tight md:text-[2rem] md:leading-tight">{title}</h1>
            {meta}
          </div>
          {description && <p className="max-w-2xl text-sm text-muted-foreground md:text-[0.95rem]">{description}</p>}
          {actions && <div className="flex flex-wrap items-center gap-2 pt-1">{actions}</div>}
        </div>
        {art && <div className="pointer-events-none hidden h-40 w-64 md:block lg:h-44 lg:w-72">{art}</div>}
      </div>
    </motion.section>
  );
}
