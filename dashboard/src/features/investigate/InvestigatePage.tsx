import { useQuery } from "@tanstack/react-query";
import { ArrowDownLeft, ArrowUpRight, FolderSearch, Search, Smartphone, Users } from "lucide-react";
import { lazy, Suspense, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PageHeader } from "@/components/shared/PageHeader";
import { Empty, ErrorState, Loading } from "@/components/shared/States";
import { DecisionBadge, RiskMeter } from "@/components/shared/Status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge, Input, Skeleton } from "@/components/ui/misc";
import { fromInvestigation } from "@/features/graph/model";
import { NetworkGraph } from "@/features/graph/NetworkGraph";
import { formatInr, formatIst, formatNumber } from "@/lib/format";
import { fetchInvestigation } from "@/lib/investigation";
import { type GeoCollection, impossibleTravel, listTransactions } from "@/services/endpoints";
import { LensHero } from "@/components/aura/heroes/LensHero";

const GeoMap = lazy(() => import("@/features/geo/GeoMap"));
const LAYER_LABEL: Record<string, string> = { rules: "Rules", gbm: "Gradient boosting", anomaly: "Anomaly", graph: "Graph" };

export default function InvestigatePage() {
  const [params, setParams] = useSearchParams();
  const account = params.get("account");
  const [draft, setDraft] = useState(account ?? "");
  const [selected, setSelected] = useState<string | null>(null);

  const inv = useQuery({ queryKey: ["investigation", account], queryFn: () => fetchInvestigation(account!, 200), enabled: !!account });
  const located = useQuery({
    queryKey: ["account-txns", account],
    queryFn: ({ signal }) => listTransactions({ page: 1, page_size: 200, payer_id: account!, sort: "event_time", order: "desc" }, { signal }),
    enabled: !!account,
  });
  const travel = useQuery({ queryKey: ["travel", 500], queryFn: ({ signal }) => impossibleTravel(500, { signal }), enabled: !!account });

  const geo = useMemo<GeoCollection | null>(() => located.data ? {
    type: "FeatureCollection",
    features: located.data.items.filter((t) => t.lat != null && t.lon != null).map((t) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [t.lon!, t.lat!] },
      properties: { txn_id: t.txn_id, decision: t.decision, risk_score: t.risk_score, amount: t.amount, city: t.city },
    })),
  } : null, [located.data]);
  const myTravel = useMemo(() => (travel.data ?? []).filter((t) => t.payer_id === account), [travel.data, account]);

  const d = inv.data;
  const totals = useMemo(() => {
    if (!d) return null;
    const out = d.timeline.filter((t) => t.direction === "out").reduce((s, t) => s + t.amount, 0);
    const inn = d.timeline.filter((t) => t.direction === "in").reduce((s, t) => s + t.amount, 0);
    return { out, inn, parties: new Set(d.timeline.map((t) => t.counterparty)).size };
  }, [d]);
  const net = useMemo(() => (d ? fromInvestigation(d) : null), [d]);

  return (
    <div className="space-y-4">
      <PageHeader art={<LensHero />} title="Investigate" description="One account in depth: what it did, why it was flagged, which devices and accounts it is tied to, and where it transacted." />
      <form className="flex max-w-xl gap-2" onSubmit={(e) => { e.preventDefault(); if (draft.trim()) { setSelected(null); setParams({ account: draft.trim() }); } }}>
        <Input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Account id, e.g. U0001234" aria-label="Account id" maxLength={64} />
        <Button type="submit"><Search className="h-4 w-4" aria-hidden />Investigate</Button>
      </form>

      {!account ? <Empty icon={FolderSearch} title="Pick an account">Paste an account id, or open one from a transaction, case or graph node.</Empty>
        : inv.isLoading ? <Loading rows={8} label="Loading account" />
        : inv.isError ? <ErrorState error={inv.error} onRetry={() => inv.refetch()} />
        : d && totals && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-mono text-base font-semibold">{d.account_id}</span>
            <Badge tone={d.masked ? "neutral" : "secondary"}>{d.masked ? "PII masked for your role" : "unmasked (admin)"}</Badge>
            {d.truncated && <Badge tone="warn">history truncated</Badge>}
          </div>

          <section className="grid grid-cols-2 gap-3 xl:grid-cols-4" aria-label="Account totals">
            {[
              ["Money out", formatInr(totals.out), ArrowUpRight],
              ["Money in", formatInr(totals.inn), ArrowDownLeft],
              ["Counterparties", formatNumber(totals.parties), Users],
              ["Devices", formatNumber(d.devices.length), Smartphone],
            ].map(([l, v, Icon]) => {
              const I = Icon as typeof Users;
              return (
                <Card key={l as string} className="p-4">
                  <p className="flex items-center gap-2 text-sm text-muted-foreground"><I className="h-4 w-4" aria-hidden />{l as string}</p>
                  <p className="mt-1 text-xl font-semibold tabular">{v as string}</p>
                </Card>
              );
            })}
          </section>

          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader><CardTitle>Why the latest decision was made</CardTitle></CardHeader>
              <CardContent>
                {d.reason_codes ? (
                  <div className="space-y-4 text-sm">
                    <div className="flex flex-wrap items-center gap-3">
                      <DecisionBadge decision={d.reason_codes.decision} />
                      <RiskMeter score={d.reason_codes.risk_score} />
                      <Link className="font-mono text-xs text-primary hover:underline" to={`/transactions?txn=${encodeURIComponent(d.reason_codes.txn_id)}`}>{d.reason_codes.txn_id}</Link>
                    </div>
                    <div>
                      <p className="mb-1 text-xs text-muted-foreground">Top contributing features (SHAP, strongest first)</p>
                      <ol className="space-y-1">
                        {d.reason_codes.codes.map((c, i) => (
                          <li key={c} className="flex items-center gap-2">
                            <span className="grid h-5 w-5 shrink-0 place-items-center rounded bg-danger/15 text-2xs font-semibold text-danger">{i + 1}</span>{c}
                          </li>
                        ))}
                      </ol>
                    </div>
                    <div>
                      <p className="mb-1 text-xs text-muted-foreground">Risk by detection layer</p>
                      <ul className="space-y-1.5">
                        {Object.entries(d.reason_codes.layer_scores).map(([k, v]) => (
                          <li key={k} className="grid grid-cols-[9rem_1fr] items-center gap-3"><span className="text-muted-foreground">{LAYER_LABEL[k] ?? k}</span><RiskMeter score={v} wide /></li>
                        ))}
                      </ul>
                    </div>
                  </div>
                ) : <p className="text-sm text-muted-foreground">No scored transactions for this account yet.</p>}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Devices</CardTitle></CardHeader>
              <CardContent>
                {d.devices.length ? (
                  <ul className="space-y-2 text-sm">
                    {d.devices.map((v) => (
                      <li key={v.device_id} className="rounded-md border border-border bg-surface p-2.5">
                        <div className="flex items-center justify-between"><span className="font-mono">{v.device_id}</span>
                          <Badge tone={v.accounts_seen > 1 ? "warn" : "neutral"}>{v.accounts_seen} account{v.accounts_seen === 1 ? "" : "s"}</Badge></div>
                        {v.other_accounts.length > 0 && <p className="mt-1 text-xs text-muted-foreground">Also used by {v.other_accounts.join(", ")}</p>}
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-sm text-muted-foreground">No devices seen.</p>}
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader><CardTitle>Transaction timeline</CardTitle><span className="text-xs text-muted-foreground">{d.timeline.length} most recent</span></CardHeader>
            <CardContent className="max-h-[420px] overflow-auto">
              {d.timeline.length ? (
                <table className="w-full text-left text-sm">
                  <thead className="sticky top-0 bg-card text-xs text-muted-foreground"><tr><th className="py-1.5">When (IST)</th><th>Direction</th><th>Counterparty</th><th className="text-right">Amount</th><th>Decision</th><th>Risk</th></tr></thead>
                  <tbody>
                    {d.timeline.map((t) => (
                      <tr key={t.txn_id} className="border-t border-border">
                        <td className="py-1.5 tabular">{formatIst(t.at)}</td>
                        <td>{t.direction === "out" ? <span className="inline-flex items-center gap-1 text-danger"><ArrowUpRight className="h-3.5 w-3.5" aria-hidden />out</span>
                          : <span className="inline-flex items-center gap-1 text-ok"><ArrowDownLeft className="h-3.5 w-3.5" aria-hidden />in</span>}</td>
                        <td><button className="text-primary hover:underline" onClick={() => { setDraft(t.counterparty); setParams({ account: t.counterparty }); }}>{t.counterparty}</button></td>
                        <td className="text-right tabular">{formatInr(t.amount, true)}</td>
                        <td><DecisionBadge decision={t.decision} /></td>
                        <td><RiskMeter score={t.risk_score} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <p className="text-sm text-muted-foreground">No transactions in the retained history.</p>}
            </CardContent>
          </Card>

          <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardHeader><CardTitle>Related accounts (≤ 2 hops)</CardTitle><Link to={`/graph?account=${encodeURIComponent(d.account_id)}`} className="text-xs text-primary hover:underline">Open in graph</Link></CardHeader>
              <CardContent>
                {net && net.nodes.length > 1 ? <NetworkGraph net={net} layout="dagre" selected={selected} onSelect={setSelected} height={360} />
                  : <p className="text-sm text-muted-foreground">No linked accounts in the recent history.</p>}
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Geographic activity</CardTitle>{myTravel.length > 0 && <Badge tone="secondary">{myTravel.length} impossible travel</Badge>}</CardHeader>
              <CardContent>
                {located.isLoading ? <Skeleton className="h-80" /> : located.isError ? <ErrorState error={located.error} />
                  : geo && geo.features.length ? <Suspense fallback={<Skeleton className="h-80" />}><GeoMap data={geo} travel={myTravel} focus height={340} /></Suspense>
                  : <p className="text-sm text-muted-foreground">No located payments from this account.</p>}
                {myTravel.length > 0 && (
                  <ul className="mt-3 space-y-1 text-xs">
                    {myTravel.slice(0, 5).map((t, i) => (
                      <li key={i} className="text-warn">{t.from.city ?? "?"} → {t.to.city ?? "?"}: {formatNumber(Math.round(t.km))} km at {formatNumber(Math.round(t.kmh))} km/h</li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
