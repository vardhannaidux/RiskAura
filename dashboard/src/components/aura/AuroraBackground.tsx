/**
 * The "aura": four large blurred colour fields drifting slowly behind every page, plus a faint star field and
 * film grain. Pure CSS transforms (GPU-composited, no JS per frame); frozen under reduced motion.
 */
export function AuroraBackground() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute -left-[20%] -top-[30%] h-[70vmax] w-[70vmax] rounded-full opacity-[0.45] blur-[100px] motion-safe:animate-[aurora-a_28s_ease-in-out_infinite]"
        style={{ background: "radial-gradient(circle, hsl(var(--aurora-1)), transparent 62%)" }} />
      <div className="absolute -right-[25%] top-[-20%] h-[65vmax] w-[65vmax] rounded-full opacity-[0.38] blur-[100px] motion-safe:animate-[aurora-b_34s_ease-in-out_infinite]"
        style={{ background: "radial-gradient(circle, hsl(var(--aurora-2)), transparent 60%)" }} />
      <div className="absolute bottom-[-35%] left-[20%] h-[60vmax] w-[80vmax] rounded-full opacity-[0.32] blur-[110px] motion-safe:animate-[aurora-c_40s_ease-in-out_infinite]"
        style={{ background: "radial-gradient(ellipse, hsl(var(--aurora-3)), transparent 60%)" }} />
      <div className="absolute bottom-[-20%] right-[-10%] h-[50vmax] w-[50vmax] rounded-full opacity-[0.26] blur-[100px] motion-safe:animate-[aurora-a_46s_ease-in-out_infinite_reverse]"
        style={{ background: "radial-gradient(circle, hsl(var(--aurora-4)), transparent 60%)" }} />
      {/* star field: two tiled layers of tiny dots */}
      <div className="absolute inset-0 opacity-[0.35] [background-image:radial-gradient(1px_1px_at_20px_30px,hsl(var(--foreground)/0.6),transparent),radial-gradient(1px_1px_at_120px_80px,hsl(var(--foreground)/0.4),transparent),radial-gradient(1.5px_1.5px_at_200px_160px,hsl(var(--secondary)/0.6),transparent)] [background-size:240px_200px] dark:block" />
      {/* film grain keeps large gradients from banding */}
      <div className="absolute inset-0 opacity-[0.06] mix-blend-overlay"
        style={{ backgroundImage: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E\")" }} />
      {/* vignette */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_40%,hsl(var(--background)/0.85))]" />
    </div>
  );
}
