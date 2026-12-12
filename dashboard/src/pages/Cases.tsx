import { useAutoAnimate } from "@formkit/auto-animate/react";
import { useCallback, useEffect, useState } from "react";
import { SignIn } from "@/components/SignIn";
import { Button } from "@/components/ui/button";
import { ApiError, getToken } from "@/lib/api";
import { assignCase, CASE_API_URL, labelCase, listCases } from "@/lib/cases";
import { MOTION_MS, prefersReducedMotion } from "@/lib/motion";
import type { CaseRow, CaseStatus } from "@/lib/types";

const FILTERS: (CaseStatus | null)[] = ["OPEN", "IN_REVIEW", "CONFIRMED_FRAUD", "FALSE_POSITIVE", null];

export default function Cases() {
  const [authed, setAuthed] = useState(Boolean(getToken()));
  const [status, setStatus] = useState<CaseStatus | null>("OPEN");
  const [cases, setCases] = useState<CaseRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // Queue reflows smoothly as cases are taken, labelled or filtered out (off under reduced motion).
  const [queueRef, enableQueueAnimation] = useAutoAnimate<HTMLDivElement>({ duration: MOTION_MS });
  useEffect(() => enableQueueAnimation(!prefersReducedMotion()), [enableQueueAnimation]);

  const fail = (e: unknown) => {
    if (e instanceof ApiError && e.status === 401) setAuthed(false);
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
        <SignIn base={CASE_API_URL} hint="Sign in to see the review queue." onSignedIn={() => setAuthed(true)} />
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
      {!error && !cases.length && <p className="text-sm text-muted-foreground">No cases.</p>}
      <div ref={queueRef} className="space-y-4">
        {cases.map((c) => {
          const open = c.status === "OPEN" || c.status === "IN_REVIEW";
          return (
            <div key={c.case_id} className="flex items-center justify-between rounded-lg border border-border p-4">
              <div>
                <div className="font-medium">{c.case_id}</div>
                <div className="text-sm text-muted-foreground">
                  score {c.risk_score.toFixed(2)} · priority {c.priority.toFixed(2)} · {c.status.toLowerCase()}
                  {c.assigned_to ? ` · ${c.assigned_to}` : ""}
                </div>
                {c.reason_codes.length > 0 && <div className="text-sm">{c.reason_codes.join(", ")}</div>}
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
