import { useAutoAnimate } from "@formkit/auto-animate/react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ScoreBar } from "@/components/DecisionChip";
import { EmptyState } from "@/components/EmptyState";
import { SignIn } from "@/components/SignIn";
import { Button } from "@/components/ui/button";
import { useToken } from "@/lib/api";
import { assignCase, CASE_API_URL, labelCase, listCases } from "@/lib/cases";
import { MOTION_MS, prefersReducedMotion } from "@/lib/motion";
import type { CaseRow, CaseStatus } from "@/lib/types";

const STATUS_STYLE: Record<CaseStatus, string> = {
  OPEN: "rounded-full bg-primary/15 px-2 py-0.5 text-xs text-primary",
  IN_REVIEW: "rounded-full bg-warn/15 px-2 py-0.5 text-xs text-warn",
  CONFIRMED_FRAUD: "rounded-full bg-danger/15 px-2 py-0.5 text-xs text-danger",
  FALSE_POSITIVE: "rounded-full bg-ok/15 px-2 py-0.5 text-xs text-ok",
};

const FILTERS: (CaseStatus | null)[] = ["OPEN", "IN_REVIEW", "CONFIRMED_FRAUD", "FALSE_POSITIVE", null];

export default function Cases() {
  const authed = Boolean(useToken());   // shared session: signs in/out with the header
  const [status, setStatus] = useState<CaseStatus | null>("OPEN");
  const [cases, setCases] = useState<CaseRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // Queue reflows smoothly as cases are taken, labelled or filtered out (off under reduced motion).
  const [queueRef, enableQueueAnimation] = useAutoAnimate<HTMLDivElement>({ duration: MOTION_MS });
  useEffect(() => enableQueueAnimation(!prefersReducedMotion()), [enableQueueAnimation]);

  const fail = (e: unknown) => {
    setError(e instanceof Error ? e.message : String(e));
  };

  const load = useCallback(() => {
    listCases(status)
      .then((c) => (setCases(c), setError(null)))
      .catch(fail);
  }, [status]);

  useEffect(() => {
    if (authed) load();
  }, [authed, load]);

  async function act(c: CaseRow, fn: () => Promise<CaseRow>) {
    setBusy(c.case_id);
    try {
      await fn();
      load();
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  }

  if (!authed) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold">Case queue</h1>
        <SignIn base={CASE_API_URL} hint="Sign in to see the review queue." onSignedIn={() => undefined} />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Case queue</h1>
      <p className="text-sm text-muted-foreground">Most uncertain first (active-learning priority).</p>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Status filter">
        {FILTERS.map((f) => (
          <Button key={f ?? "ALL"} size="sm" variant={f === status ? "default" : "outline"} onClick={() => setStatus(f)}>
            {f ? f.replace("_", " ").toLowerCase() : "all"}
          </Button>
        ))}
      </div>
      {error && <p role="alert" className="text-sm text-red-500">{error}</p>}
      {!error && !cases.length && (
        <EmptyState title="No cases.">
          REVIEW decisions open cases here, most uncertain first. Launch a scenario to create some.
        </EmptyState>
      )}
      <div ref={queueRef} className="space-y-4">
        {cases.map((c) => {
          const open = c.status === "OPEN" || c.status === "IN_REVIEW";
          return (
            <div key={c.case_id}
              className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-card p-4">
              <div className="min-w-0 flex-1 space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-sm font-medium">{c.case_id}</span>
                  <span className={STATUS_STYLE[c.status]}>{c.status.replace("_", " ").toLowerCase()}</span>
                  {c.assigned_to && <span className="text-xs text-muted-foreground">· {c.assigned_to}</span>}
                </div>
                <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
                  <ScoreBar score={c.risk_score} />
                  <span>priority {c.priority.toFixed(2)}</span>
                  <span>payer{" "}
                    <Link to={`/investigate?account=${encodeURIComponent(c.payer_id)}`} className="text-primary hover:underline">
                      {c.payer_id}
                    </Link>
                  </span>
                </div>
                {c.reason_codes.length > 0 && (
                  <ul className="flex flex-wrap gap-1.5">
                    {c.reason_codes.slice(0, 4).map((r) => (
                      <li key={r} className="rounded-md bg-muted px-2 py-0.5 text-xs">{r}</li>
                    ))}
                  </ul>
                )}
              </div>
              {open && (
                <div className="flex gap-2">
                  {c.status === "OPEN" && (
                    <Button size="sm" variant="outline" disabled={busy === c.case_id}
                      onClick={() => act(c, () => assignCase(c.case_id))}>Take</Button>
                  )}
                  <Button size="sm" variant="destructive" disabled={busy === c.case_id}
                    onClick={() => act(c, () => labelCase(c.case_id, true))}>Fraud</Button>
                  <Button size="sm" variant="outline" disabled={busy === c.case_id}
                    onClick={() => act(c, () => labelCase(c.case_id, false))}>Not fraud</Button>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
