import { useQuery } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { Link } from "react-router-dom";
import { ErrorState, Loading } from "@/components/shared/States";
import { DecisionBadge, RiskMeter } from "@/components/shared/Status";
import { Dialog, SheetContent } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/misc";
import { formatInr, formatIst, formatMs } from "@/lib/format";
import { getTransaction } from "@/services/endpoints";

const LAYER_LABEL: Record<string, string> = { rules: "Rules", gbm: "Gradient boosting", anomaly: "Anomaly (Isolation Forest)", graph: "Graph" };

/** Side drawer with everything known about one transaction (GET /v1/transactions/{id}). */
export function TxnDetail({ txnId, onClose }: { txnId: string | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["txn", txnId], queryFn: ({ signal }) => getTransaction(txnId!, { signal }), enabled: !!txnId });
  const t = q.data;
  return (
    <Dialog open={!!txnId} onOpenChange={(o) => !o && onClose()}>
      <SheetContent title={txnId ?? ""} description="Transaction detail">
        {q.isLoading ? <Loading rows={6} /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : t && (
          <div className="space-y-6 text-sm">
            <div className="flex flex-wrap items-center gap-3">
              <DecisionBadge decision={t.decision} degraded={t.degraded} />
              <span className="text-2xl font-semibold tabular">{formatInr(t.amount, true)}</span>
            </div>
            <RiskMeter score={t.risk_score} wide className="max-w-sm" />
            <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-2">
              <dt className="text-muted-foreground">Time</dt><dd>{formatIst(t.event_time)}</dd>
              <dt className="text-muted-foreground">Payer</dt>
              <dd><Link className="text-primary hover:underline" to={`/investigate?account=${encodeURIComponent(t.payer_id)}`}>{t.payer_id}</Link>
                {t.payer_vpa && <span className="ml-2 text-muted-foreground">{t.payer_vpa}</span>}</dd>
              <dt className="text-muted-foreground">Payee</dt>
              <dd><Link className="text-primary hover:underline" to={`/investigate?account=${encodeURIComponent(t.payee_id)}`}>{t.payee_id}</Link>
                {t.payee_vpa && <span className="ml-2 text-muted-foreground">{t.payee_vpa}</span>}</dd>
              <dt className="text-muted-foreground">Type / channel</dt><dd>{t.txn_type ?? "—"} · {t.channel ?? "—"}</dd>
              <dt className="text-muted-foreground">Location</dt><dd>{t.city ?? "—"}{t.lat != null && t.lon != null ? ` (${t.lat.toFixed(3)}, ${t.lon.toFixed(3)})` : ""}</dd>
              <dt className="text-muted-foreground">Latency</dt><dd className="tabular">{formatMs(t.latency_ms)}</dd>
              <dt className="text-muted-foreground">Model</dt><dd className="break-all font-mono text-xs">{t.model_version ?? "—"}</dd>
            </dl>
            <section>
              <h3 className="mb-2 font-medium">Why</h3>
              {t.reason_codes.length ? (
                <ol className="list-decimal space-y-1 pl-5">{t.reason_codes.map((r) => <li key={r}>{r}</li>)}</ol>
              ) : <p className="text-muted-foreground">{t.decision ? "No risk signals." : "Not scored yet."}</p>}
              {t.rules_fired && t.rules_fired.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">{t.rules_fired.map((r) => <Badge key={r} tone="warn">{r}</Badge>)}</div>
              )}
            </section>
            {t.layer_scores && Object.keys(t.layer_scores).length > 0 && (
              <section>
                <h3 className="mb-2 font-medium">Layer scores</h3>
                <ul className="space-y-2">
                  {Object.entries(t.layer_scores).map(([k, v]) => (
                    <li key={k} className="grid grid-cols-[11rem_1fr] items-center gap-3">
                      <span className="text-muted-foreground">{LAYER_LABEL[k] ?? k}</span><RiskMeter score={v} wide />
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <Link to={`/investigate?account=${encodeURIComponent(t.payer_id)}`} className="inline-flex items-center gap-1 text-primary hover:underline">
              Investigate the payer <ExternalLink className="h-3.5 w-3.5" aria-hidden />
            </Link>
          </div>
        )}
      </SheetContent>
    </Dialog>
  );
}
