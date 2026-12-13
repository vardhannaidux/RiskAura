import { AlertTriangle, Ban, CheckCircle2, CircleHelp, CircleSlash, Clock, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { Badge, type BadgeTone } from "@/components/ui/misc";
import type { HealthStatus } from "@/services/endpoints";
import type { Decision } from "@/lib/types";
import { cn } from "@/lib/utils";

const DECISION: Record<Decision, { tone: BadgeTone; Icon: typeof ShieldCheck; label: string }> = {
  APPROVE: { tone: "ok", Icon: ShieldCheck, label: "Approve" },
  REVIEW: { tone: "warn", Icon: ShieldAlert, label: "Review" },
  DECLINE: { tone: "danger", Icon: Ban, label: "Decline" },
};

/** Decision with icon + text (never colour alone). Null = not decided yet. */
export function DecisionBadge({ decision, degraded, className }: { decision: Decision | null | undefined; degraded?: boolean | null; className?: string }) {
  if (!decision) {
    return <Badge className={className}><Clock className="h-3 w-3" aria-hidden />Pending</Badge>;
  }
  const d = DECISION[decision];
  return (
    <Badge tone={d.tone} className={className} title={degraded ? "Decided by rules only (model layers unavailable)" : undefined}>
      <d.Icon className="h-3 w-3" aria-hidden />{d.label}{degraded ? " · rules only" : ""}
    </Badge>
  );
}

const HEALTH: Record<HealthStatus, { tone: BadgeTone; Icon: typeof CheckCircle2; label: string }> = {
  ok: { tone: "ok", Icon: CheckCircle2, label: "Healthy" },
  degraded: { tone: "warn", Icon: AlertTriangle, label: "Degraded" },
  down: { tone: "danger", Icon: XCircle, label: "Down" },
  unknown: { tone: "neutral", Icon: CircleHelp, label: "Unknown" },
};

export function HealthBadge({ status }: { status: HealthStatus }) {
  const h = HEALTH[status] ?? HEALTH.unknown;
  return <Badge tone={h.tone}><h.Icon className="h-3 w-3" aria-hidden />{h.label}</Badge>;
}

/** Risk score as a bar + number, banded at the engine's thresholds (review 0.35, decline 0.80). */
export function RiskMeter({ score, className, wide }: { score: number | null | undefined; className?: string; wide?: boolean }) {
  if (score === null || score === undefined) {
    return <span className="inline-flex items-center gap-1 text-xs text-muted-foreground"><CircleSlash className="h-3 w-3" aria-hidden />n/a</span>;
  }
  const pct = Math.max(0, Math.min(1, score)) * 100;
  const tone = score >= 0.8 ? "bg-danger" : score >= 0.35 ? "bg-warn" : "bg-ok";
  const band = score >= 0.8 ? "high" : score >= 0.35 ? "medium" : "low";
  return (
    <div className={cn("flex items-center gap-2", className)} role="meter" aria-valuemin={0} aria-valuemax={1}
      aria-valuenow={Number(score.toFixed(3))} aria-label={`Risk score ${score.toFixed(2)} (${band})`}>
      <div className={cn("h-1.5 overflow-hidden rounded-full bg-muted", wide ? "w-full" : "w-16")}>
        <div className={cn("h-full rounded-full transition-[width] duration-300", tone)} style={{ width: `${pct}%` }} />
      </div>
      <span className="tabular w-9 text-right text-xs text-muted-foreground">{score.toFixed(2)}</span>
    </div>
  );
}
