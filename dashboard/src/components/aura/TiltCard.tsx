import { motion, useMotionValue, useSpring, useTransform } from "framer-motion";
import type { ReactNode } from "react";
import { prefersReducedMotion } from "@/lib/motion";
import { cn } from "@/lib/utils";

/**
 * Glass card that tilts a few degrees towards the pointer (3D, spring physics) and lights a glow under it.
 * Purely decorative motion: content never moves out of place, and reduced motion turns it off.
 */
export function TiltCard({ children, className, max = 6 }: { children: ReactNode; className?: string; max?: number }) {
  const x = useMotionValue(0.5);
  const y = useMotionValue(0.5);
  const rx = useSpring(useTransform(y, [0, 1], [max, -max]), { stiffness: 220, damping: 22 });
  const ry = useSpring(useTransform(x, [0, 1], [-max, max]), { stiffness: 220, damping: 22 });
  const glowX = useTransform(x, (v) => `${v * 100}%`);
  const glowY = useTransform(y, (v) => `${v * 100}%`);
  const off = prefersReducedMotion();
  return (
    <motion.div
      onPointerMove={(e) => {
        if (off || e.pointerType !== "mouse") return;
        const r = e.currentTarget.getBoundingClientRect();
        x.set((e.clientX - r.left) / r.width);
        y.set((e.clientY - r.top) / r.height);
      }}
      onPointerLeave={() => { x.set(0.5); y.set(0.5); }}
      style={off ? undefined : { rotateX: rx, rotateY: ry, transformPerspective: 900 }}
      whileHover={off ? undefined : { y: -3 }}
      transition={{ type: "spring", stiffness: 260, damping: 24 }}
      className={cn("group aura-border relative overflow-hidden rounded-xl bg-card/55 backdrop-blur-xl shadow-soft transition-shadow hover:aura-glow", className)}
    >
      <motion.div aria-hidden className="pointer-events-none absolute -inset-px opacity-0 transition-opacity duration-300 group-hover:opacity-100"
        style={{ background: useTransform([glowX, glowY], ([gx, gy]) => `radial-gradient(260px circle at ${gx} ${gy}, hsl(var(--primary) / 0.18), transparent 60%)`) }} />
      <div className="relative">{children}</div>
    </motion.div>
  );
}
