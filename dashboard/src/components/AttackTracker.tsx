import { CheckCircle2, Loader2 } from "lucide-react";
import { DecisionStream } from "@/components/DecisionStream";
import { Card, CardContent } from "@/components/ui/card";
import { type AttackResult, label } from "@/lib/attacks";
import type { DecisionEvent } from "@/lib/types";

export interface AttackProgress {
  sent: number;
  scored: number;
  caught: number;          // REVIEW or DECLINE
  declined: number;
  decisions: DecisionEvent[];
}

/** How many of one launch's transactions have been scored and flagged so far. */
export function attackProgress(result: AttackResult, decisions: DecisionEvent[]): AttackProgress {
  const ids = new Set(result.txn_ids);
  const mine = decisions.filter((d) => ids.has(d.txn_id));
  return {
    sent: result.txn_ids.length || result.transactions,
    scored: mine.length,
    caught: mine.filter((d) => d.decision !== "APPROVE").length,
    declined: mine.filter((d) => d.decision === "DECLINE").length,
    decisions: mine,
  };
}

/** One launched attack: progress through the pipeline and the decisions it produced. */
export function AttackTracker({ result, decisions, at }: { result: AttackResult; decisions: DecisionEvent[]; at: number }) {
  const p = attackProgress(result, decisions);
  const done = p.sent > 0 && p.scored >= p.sent;
  const rate = p.scored ? p.caught / p.scored : 0;
  return (
    <Card>
      <CardContent className="space-y-3 pt-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-medium">
            {done ? <CheckCircle2 className="h-4 w-4 text-ok" aria-hidden />
              : <Loader2 className="h-4 w-4 animate-spin text-muted-foreground motion-reduce:animate-none" aria-hidden />}
            {label(result.scenario)}
            <span className="text-xs font-normal text-muted-foreground">
              {result.incidents} incident(s) · {new Date(at).toLocaleTimeString()}
            </span>
          </div>
          <div className="text-sm" aria-label="Attack outcome">
            <span className="font-semibold tabular-nums">{p.caught}</span>
            <span className="text-muted-foreground"> of {p.scored} scored flagged</span>
            {p.scored > 0 && <span className="ml-2 rounded-full bg-primary/15 px-2 py-0.5 text-xs text-primary">{(rate * 100).toFixed(0)}% caught</span>}
          </div>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuemin={0}
          aria-valuemax={p.sent} aria-valuenow={p.scored} aria-label="Transactions scored">
          <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${p.sent ? (p.scored / p.sent) * 100 : 0}%` }} />
        </div>
        <div className="text-xs text-muted-foreground">
          {p.scored}/{p.sent} transactions scored · {p.declined} declined · {p.caught - p.declined} sent to review
        </div>
        {p.decisions.length > 0 && <DecisionStream decisions={p.decisions} limit={5} />}
      </CardContent>
    </Card>
  );
}
