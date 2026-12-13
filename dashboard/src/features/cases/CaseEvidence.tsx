import { useQuery } from "@tanstack/react-query";
import { History, Lock } from "lucide-react";
import { Link } from "react-router-dom";
import { RoleGate } from "@/app/guards";
import { ErrorState, Loading } from "@/components/shared/States";
import { DecisionBadge, RiskMeter } from "@/components/shared/Status";
import { Dialog, SheetContent } from "@/components/ui/dialog";
import { formatInr, formatIst } from "@/lib/format";
import type { CaseRow } from "@/lib/types";
import { auditTrail, getTransaction } from "@/services/endpoints";

function Audit({ caseId }: { caseId: string }) {
  const q = useQuery({ queryKey: ["audit", caseId], queryFn: ({ signal }) => auditTrail(caseId, 50, { signal }) });
  if (q.isLoading) return <Loading rows={3} />;
  if (q.isError) return <ErrorState error={q.error} />;
  if (!q.data?.length) return <p className="text-muted-foreground">No audit entries.</p>;
  return (
    <ol className="relative space-y-3 border-l border-border pl-4">
      {q.data.map((a, i) => (
        <li key={i}>
          <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-primary" aria-hidden />
          <p className="font-medium">{a.action.replace(/_/g, " ").toLowerCase()}</p>
          <p className="text-xs text-muted-foreground">{a.actor} · {typeof a.at === "number" ? formatIst(a.at) : String(a.at ?? "")}</p>
        </li>
      ))}
    </ol>
  );
}

/** Everything an analyst needs before labelling: the case, its transaction, and who did what. */
export function CaseEvidence({ c, onClose }: { c: CaseRow | null; onClose: () => void }) {
  const txn = useQuery({ queryKey: ["txn", c?.txn_id], queryFn: ({ signal }) => getTransaction(c!.txn_id, { signal }), enabled: !!c });
  return (
    <Dialog open={!!c} onOpenChange={(o) => !o && onClose()}>
      <SheetContent title={c?.case_id ?? ""} description="Case evidence">
        {c && (
          <div className="space-y-6 text-sm">
            <dl className="grid grid-cols-[8rem_1fr] gap-y-2">
              <dt className="text-muted-foreground">Status</dt><dd className="capitalize">{c.status.replace("_", " ").toLowerCase()}{c.assigned_to ? ` · ${c.assigned_to}` : ""}</dd>
              <dt className="text-muted-foreground">Opened</dt><dd>{formatIst(c.created_at)}</dd>
              <dt className="text-muted-foreground">Priority</dt><dd className="tabular">{c.priority.toFixed(2)} (closest to the threshold first)</dd>
              <dt className="text-muted-foreground">Risk</dt><dd><RiskMeter score={c.risk_score} /></dd>
              <dt className="text-muted-foreground">Payer</dt><dd><Link className="text-primary hover:underline" to={`/investigate?account=${encodeURIComponent(c.payer_id)}`}>{c.payer_id}</Link></dd>
              {c.notes && <><dt className="text-muted-foreground">Notes</dt><dd>{c.notes}</dd></>}
            </dl>
            <section>
              <h3 className="mb-2 font-medium">Transaction</h3>
              {txn.isLoading ? <Loading rows={3} /> : txn.isError ? <ErrorState error={txn.error} /> : txn.data && (
                <div className="space-y-2 rounded-md border border-border bg-surface p-3">
                  <div className="flex items-center justify-between"><span className="font-mono text-xs">{txn.data.txn_id}</span><DecisionBadge decision={txn.data.decision} /></div>
                  <p className="text-lg font-semibold tabular">{formatInr(txn.data.amount, true)} <span className="text-sm font-normal text-muted-foreground">to {txn.data.payee_id} · {txn.data.city ?? "—"}</span></p>
                  <p className="text-xs text-muted-foreground">{formatIst(txn.data.event_time)} · {txn.data.channel} · {txn.data.txn_type}</p>
                  <Link to={`/transactions?txn=${encodeURIComponent(txn.data.txn_id)}`} className="text-xs text-primary hover:underline">Full transaction detail</Link>
                </div>
              )}
            </section>
            <section>
              <h3 className="mb-2 font-medium">Reasons</h3>
              {c.reason_codes.length ? <ol className="list-decimal space-y-1 pl-5">{c.reason_codes.map((r) => <li key={r}>{r}</li>)}</ol> : <p className="text-muted-foreground">None recorded.</p>}
            </section>
            <section>
              <h3 className="mb-2 flex items-center gap-2 font-medium"><History className="h-4 w-4" aria-hidden />Audit trail</h3>
              <RoleGate need="admin" fallback={<p className="flex items-center gap-2 text-muted-foreground"><Lock className="h-3.5 w-3.5" aria-hidden />The audit log is visible to admins.</p>}>
                <Audit caseId={c.case_id} />
              </RoleGate>
            </section>
          </div>
        )}
      </SheetContent>
    </Dialog>
  );
}
