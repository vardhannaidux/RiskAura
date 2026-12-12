import type { Decision } from "@/lib/types";
import { cn } from "@/lib/utils";

const STYLE: Record<Decision, string> = {
  APPROVE: "bg-ok/15 text-ok",
  REVIEW: "bg-warn/15 text-warn",
  DECLINE: "bg-danger/15 text-danger",
};

export function DecisionChip({ decision, degraded }: { decision: Decision; degraded?: boolean }) {
  return (
    <span className={cn("inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold", STYLE[decision])}
      title={degraded ? "Decided without the model layers (degraded)" : undefined}>
      {decision}{degraded ? " (rules only)" : ""}
    </span>
  );
}

/** Thin bar for a 0..1 risk score, coloured by band. */
export function ScoreBar({ score }: { score: number }) {
  const pct = Math.max(0, Math.min(1, score)) * 100;
  const tone = score >= 0.8 ? "bg-danger" : score >= 0.35 ? "bg-warn" : "bg-ok";
  return (
    <div className="flex items-center gap-2" aria-label={`risk score ${score.toFixed(2)}`}>
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full", tone)} style={{ width: `${pct}%` }} />
      </div>
      <span className="tabular-nums text-xs text-muted-foreground">{score.toFixed(2)}</span>
    </div>
  );
}
