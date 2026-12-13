/** Shared SVG gradients for the hero illustrations (ids are per-illustration to avoid clashes). */
export function AuraDefs({ id }: { id: string }) {
  return (
    <defs>
      <linearGradient id={`${id}-a`} x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor="#a78bfa" /><stop offset="0.55" stopColor="#22d3ee" /><stop offset="1" stopColor="#2dd4bf" />
      </linearGradient>
      <radialGradient id={`${id}-glow`}>
        <stop offset="0" stopColor="#8b5cf6" stopOpacity="0.55" /><stop offset="1" stopColor="#8b5cf6" stopOpacity="0" />
      </radialGradient>
      <filter id={`${id}-blur`} x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3" /></filter>
    </defs>
  );
}
