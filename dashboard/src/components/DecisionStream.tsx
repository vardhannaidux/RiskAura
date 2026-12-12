import { useAutoAnimate } from "@formkit/auto-animate/react";
import { useEffect } from "react";
import { DecisionChip, ScoreBar } from "@/components/DecisionChip";
import { MOTION_MS, prefersReducedMotion } from "@/lib/motion";
import type { DecisionEvent } from "@/lib/types";

function ago(ms: number, now: number): string {
  const s = Math.max(0, Math.round((now - ms) / 1000));
  return s < 60 ? `${s}s ago` : `${Math.round(s / 60)}m ago`;
}

/** Newest decisions first, each with its decision, risk, latency and top reason. */
export function DecisionStream({ decisions, limit = 10, now = Date.now() }: {
  decisions: DecisionEvent[];
  limit?: number;
  now?: number;
}) {
  const [parent, enable] = useAutoAnimate<HTMLUListElement>({ duration: MOTION_MS });
  useEffect(() => enable(!prefersReducedMotion()), [enable]);
  return (
    <ul ref={parent} className="divide-y divide-border" aria-label="Latest decisions">
      {decisions.slice(0, limit).map((d) => (
        <li key={d.txn_id} className="grid grid-cols-[auto_1fr_auto] items-center gap-3 py-2 text-sm">
          <DecisionChip decision={d.decision} degraded={d.degraded} />
          <div className="min-w-0">
            <div className="truncate font-mono text-xs text-muted-foreground">{d.txn_id} · {d.payer_id}</div>
            <div className="truncate">{d.reason_codes[0] ?? "No risk signals"}</div>
          </div>
          <div className="flex flex-col items-end gap-1">
            <ScoreBar score={d.risk_score} />
            <span className="text-xs text-muted-foreground">{d.latency_ms.toFixed(0)} ms · {ago(d.decided_at, now)}</span>
          </div>
        </li>
      ))}
    </ul>
  );
}
