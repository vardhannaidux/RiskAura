import { useId } from "react";
import { cn } from "@/lib/utils";

/**
 * Risk Aura mark: a shield whose inner glyph is an "A" built from a payment pulse, wrapped in a rotating
 * aurora halo. `animated` spins the halo and pulses the core (CSS only, off under reduced motion).
 */
export function AuraLogo({ size = 36, animated = false, className, title }: {
  size?: number; animated?: boolean; className?: string; title?: string;
}) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={cn("shrink-0 overflow-visible", className)}
      role={title ? "img" : undefined} aria-hidden={title ? undefined : true} aria-label={title}>
      <defs>
        <linearGradient id={`${id}g`} x1="8" y1="6" x2="56" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#a78bfa" /><stop offset="0.5" stopColor="#22d3ee" /><stop offset="1" stopColor="#2dd4bf" />
        </linearGradient>
        <linearGradient id={`${id}f`} x1="32" y1="8" x2="32" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#1e1b4b" /><stop offset="1" stopColor="#0b1030" />
        </linearGradient>
        <radialGradient id={`${id}r`}><stop offset="0" stopColor="#8b5cf6" stopOpacity="0.55" /><stop offset="1" stopColor="#8b5cf6" stopOpacity="0" /></radialGradient>
      </defs>
      <circle cx="32" cy="32" r="31" fill={`url(#${id}r)`} className={animated ? "motion-safe:animate-[aura-breathe_3.2s_ease-in-out_infinite]" : undefined} style={{ transformOrigin: "32px 32px" }} />
      {/* halo: two broken arcs, rotating */}
      <g className={animated ? "motion-safe:animate-[spin_14s_linear_infinite]" : undefined} style={{ transformOrigin: "32px 32px" }}>
        <circle cx="32" cy="32" r="29" fill="none" stroke={`url(#${id}g)`} strokeWidth="2" strokeLinecap="round" strokeDasharray="58 24 14 86" opacity="0.9" />
        <circle cx="32" cy="32" r="29" fill="none" stroke={`url(#${id}g)`} strokeWidth="1" strokeDasharray="2 6" opacity="0.35" />
      </g>
      {/* shield */}
      <path d="M32 9 L50 15.5 V31 C50 43 42 51 32 55 C22 51 14 43 14 31 V15.5 Z" fill={`url(#${id}f)`} stroke={`url(#${id}g)`} strokeWidth="2.4" strokeLinejoin="round" />
      {/* "A" made of a pulse: up-stroke, crossbar as the heartbeat */}
      <path d="M22.5 42 L32 19 L41.5 42" fill="none" stroke={`url(#${id}g)`} strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M24.5 34 H28 L30 30.5 L32.5 37 L34.5 33 H39.5" fill="none" stroke="#e0f2fe" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="32" cy="19" r="2.4" fill="#e0f2fe" className={animated ? "motion-safe:animate-pulse" : undefined} />
    </svg>
  );
}

/** Logo plus wordmark. */
export function AuraWordmark({ size = 36, animated, sub }: { size?: number; animated?: boolean; sub?: string }) {
  return (
    <span className="flex items-center gap-2.5">
      <AuraLogo size={size} animated={animated} />
      <span className="leading-tight">
        <span className="text-aurora block text-[1.05em] font-bold tracking-tight">Risk Aura</span>
        {sub && <span className="block text-2xs font-normal text-muted-foreground">{sub}</span>}
      </span>
    </span>
  );
}
