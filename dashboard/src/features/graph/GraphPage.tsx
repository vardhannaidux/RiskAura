import { useQuery } from "@tanstack/react-query";
import { ArrowDownLeft, ArrowUpRight, Network as NetIcon, Search, Smartphone } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PageHeader } from "@/components/shared/PageHeader";
import { Empty, ErrorState, Loading } from "@/components/shared/States";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge, Input, Select, Switch, Tabs, TabsList, TabsTrigger } from "@/components/ui/misc";
import { formatInr, formatInrCompact, formatNumber, formatPct } from "@/lib/format";
import { fetchInvestigation } from "@/lib/investigation";
import { cn } from "@/lib/utils";
import { muleRings } from "@/services/endpoints";
import { filterNetwork, fromInvestigation, fromRing, type Network, nodeStats } from "./model";
import { type LayoutName, NetworkGraph } from "./NetworkGraph";
import { Scene } from "@/components/aura/Scene";
import { LensHero } from "@/components/aura/heroes/LensHero";

function Inspector({ net, id }: { net: Network; id: string }) {
  const s = nodeStats(net, id);
  const node = net.nodes.find((n) => n.id === id);
  return (
    <div className="space-y-3 text-sm">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono font-medium">{id}</span>
        {node?.central && <Badge tone="danger">high centrality</Badge>}
      </div>
      <dl className="grid grid-cols-2 gap-2">
        <div className="rounded-md bg-surface p-2"><dt className="flex items-center gap-1 text-xs text-muted-foreground"><ArrowDownLeft className="h-3 w-3" aria-hidden />Money in</dt><dd className="tabular font-medium">{formatInr(s.inflow)}</dd></div>
        <div className="rounded-md bg-surface p-2"><dt className="flex items-center gap-1 text-xs text-muted-foreground"><ArrowUpRight className="h-3 w-3" aria-hidden />Money out</dt><dd className="tabular font-medium">{formatInr(s.outflow)}</dd></div>
        <div className="rounded-md bg-surface p-2"><dt className="text-xs text-muted-foreground">Links</dt><dd className="tabular font-medium">{s.degree}</dd></div>
        <div className="rounded-md bg-surface p-2"><dt className="flex items-center gap-1 text-xs text-muted-foreground"><Smartphone className="h-3 w-3" aria-hidden />Shared devices</dt><dd className="tabular font-medium">{s.sharedDevices}</dd></div>
      </dl>
      {s.inflow > 0 && s.outflow > 0 && (
        <p className="text-xs text-warn">Pass-through ratio {formatPct(Math.min(s.inflow, s.outflow) / Math.max(s.inflow, s.outflow), 0)}: money in and straight out is typical of a mule.</p>
      )}
      <div>
        <p className="mb-1 text-xs text-muted-foreground">Neighbours</p>
        <p className="text-xs">{s.neighbours.join(", ") || "none"}</p>
      </div>
      <Button asChild size="sm" variant="outline"><Link to={`/investigate?account=${encodeURIComponent(id)}`}>Investigate account</Link></Button>
    </div>
  );
}

export default function GraphPage() {
  const [params, setParams] = useSearchParams();
  const [mode, setMode] = useState<"rings" | "account">(params.get("account") ? "account" : "rings");
  const [ringId, setRingId] = useState<string | null>(null);
  const [accountDraft, setAccountDraft] = useState(params.get("account") ?? "");
  const account = params.get("account");
  const [picked, setPicked] = useState<LayoutName | null>(null);   // null = choose by graph size
  const [showDevices, setShowDevices] = useState(true);
  const [minAmount, setMinAmount] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);

  const rings = useQuery({ queryKey: ["rings"], queryFn: ({ signal }) => muleRings({ min_size: 3, limit: 20 }, { signal }), refetchInterval: 30_000 });
  const inv = useQuery({ queryKey: ["investigation", account], queryFn: () => fetchInvestigation(account!), enabled: mode === "account" && !!account });

  const ring = rings.data?.rings.find((r) => r.id === ringId) ?? rings.data?.rings[0] ?? null;
  // 3D hero: the largest detected ring as a constellation (capped so the layout stays cheap)
  const topRing = useMemo(() => {
    const r = rings.data?.rings[0];
    if (!r) return null;
    const hubs = new Set(r.central.slice(0, 2).map((c) => c.account_id));
    const keep = new Set(r.members.slice(0, 60));
    const top = Math.max(...r.central.map((c) => c.pagerank), 1e-9);
    const pr = new Map(r.central.map((c) => [c.account_id, c.pagerank / top]));
    return {
      nodes: [...keep].map((id) => ({ id, weight: pr.get(id) ?? 0.2, hot: hubs.has(id) })),
      edges: r.edges.filter((e) => keep.has(e.source) && keep.has(e.target)).map((e) => ({ source: e.source, target: e.target })),
    };
  }, [rings.data]);
  const base = useMemo<Network | null>(() => (mode === "rings" ? (ring ? fromRing(ring) : null) : inv.data ? fromInvestigation(inv.data) : null), [mode, ring, inv.data]);
  const net = useMemo(() => (base ? filterNetwork(base, { showDevices, minAmount, keep: account ?? undefined }) : null), [base, showDevices, minAmount, account]);
  // a hierarchy reads well for small rings; large ones are clearer force-directed
  const layout: LayoutName = picked ?? ((net?.nodes.length ?? 0) > 30 ? "cose" : "dagre");

  return (
    <div className="space-y-4">
      <PageHeader art={topRing ? <Scene name="constellation" className="h-full w-full" nodes={topRing.nodes} edges={topRing.edges} /> : <LensHero />} title="Graph intelligence"
        description="Money flows and shared devices between accounts. Communities that move money in and straight out, or share phones, are likely mule rings." />

      <Tabs value={mode} onValueChange={(v) => { setMode(v as typeof mode); setSelected(null); }}>
        <TabsList><TabsTrigger value="rings">Detected rings</TabsTrigger><TabsTrigger value="account">Explore an account</TabsTrigger></TabsList>
      </Tabs>

      <div className="grid gap-4 xl:grid-cols-[20rem_1fr_18rem]">
        <Card className="xl:max-h-[640px] xl:overflow-y-auto">
          {mode === "rings" ? (
            <>
              <CardHeader><CardTitle>Rings by money moved</CardTitle>
                {rings.data && <span className="text-xs text-muted-foreground">{formatNumber(rings.data.count)} found</span>}</CardHeader>
              <CardContent>
                {rings.isLoading ? <Loading rows={5} /> : rings.isError ? <ErrorState error={rings.error} onRetry={() => rings.refetch()} />
                  : !rings.data?.rings.length ? <Empty icon={NetIcon} title="No rings detected yet">Launch the mule-ring layering or cash-out fan-out scenario, then come back.</Empty>
                  : (
                  <ul className="space-y-2" aria-label="Detected rings">
                    {rings.data.rings.map((r) => (
                      <li key={r.id}>
                        <button onClick={() => { setRingId(r.id); setSelected(null); }} aria-pressed={ring?.id === r.id}
                          className={cn("w-full rounded-md border p-3 text-left text-sm transition-colors hover:bg-muted/40",
                            ring?.id === r.id ? "border-primary/60 bg-primary/5" : "border-border")}>
                          <div className="flex items-center justify-between"><span className="font-medium">{r.size} accounts</span>
                            <span className="tabular font-semibold">{formatInrCompact(r.total_inr)}</span></div>
                          <div className="mt-1 flex items-center justify-between text-xs text-muted-foreground">
                            <span>hub {r.central[0]?.account_id ?? "—"}</span>
                            <Badge tone={r.flagged_share >= 0.5 ? "danger" : r.flagged_share > 0 ? "warn" : "neutral"}>{formatPct(r.flagged_share, 0)} flagged</Badge>
                          </div>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </>
          ) : (
            <>
              <CardHeader><CardTitle>Account neighbourhood (2 hops)</CardTitle></CardHeader>
              <CardContent>
                <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); const p = new URLSearchParams(params); if (accountDraft.trim()) p.set("account", accountDraft.trim()); setParams(p); }}>
                  <Input value={accountDraft} onChange={(e) => setAccountDraft(e.target.value)} placeholder="Account id, e.g. U0001234" aria-label="Account id" maxLength={64} />
                  <Button type="submit" size="icon" aria-label="Show graph"><Search className="h-4 w-4" aria-hidden /></Button>
                </form>
                {inv.isError && <div className="mt-3"><ErrorState error={inv.error} /></div>}
              </CardContent>
            </>
          )}
        </Card>

        <div className="space-y-3">
          <Card className="flex flex-wrap items-center gap-3 p-3 text-sm">
            <label htmlFor="graph-layout" className="flex items-center gap-2">Layout</label>
              <Select id="graph-layout" value={layout} onChange={(e) => setPicked(e.target.value as LayoutName)}>
                <option value="dagre">Hierarchical (money flow)</option><option value="breadthfirst">Breadth-first</option>
                <option value="cose">Force-directed</option><option value="concentric">Concentric by centrality</option>
              </Select>
            <span className="flex items-center gap-2"><Switch checked={showDevices} onCheckedChange={setShowDevices} aria-label="Show shared-device links" /><span aria-hidden>Shared devices</span></span>
            <label htmlFor="graph-min" className="flex items-center gap-2">Min amount</label>
              <Select id="graph-min" value={minAmount} onChange={(e) => setMinAmount(Number(e.target.value))}>
                {[0, 1000, 5000, 20000, 100000].map((v) => <option key={v} value={v}>{v ? formatInr(v) : "Any"}</option>)}
              </Select>
          </Card>
          {(mode === "rings" ? rings.isLoading : inv.isLoading) ? <Loading rows={8} /> : net && net.nodes.length ? (
            <>
              <NetworkGraph net={net} layout={layout} selected={selected} onSelect={setSelected} />
              <div className="flex flex-wrap gap-4 text-xs text-muted-foreground" aria-label="Legend">
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-primary" aria-hidden />account</span>
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-danger" aria-hidden />high centrality / subject</span>
                <span>→ money (width = amount)</span>
                <span className="text-secondary">- - shared device</span>
              </div>
              <details className="text-sm">
                <summary className="cursor-pointer text-xs text-muted-foreground">Links as a table</summary>
                <table className="mt-2 w-full text-left text-xs"><thead className="text-muted-foreground"><tr><th>From</th><th>To</th><th>Kind</th><th>Amount</th><th>Count</th></tr></thead>
                  <tbody className="tabular">{net.edges.map((e, i) => <tr key={i} className="border-t border-border"><td className="py-1">{e.source}</td><td>{e.target}</td><td>{e.kind.replace("_", " ")}</td><td>{e.kind === "money" ? formatInr(e.amount) : "—"}</td><td>{e.count}</td></tr>)}</tbody></table>
              </details>
            </>
          ) : <Empty icon={NetIcon} title={mode === "account" && !account ? "Enter an account to explore" : "Nothing to draw"}>
                {mode === "account" ? "The graph shows accounts within two hops: money moved and shared devices." : "No ring matches these filters."}</Empty>}
        </div>

        <Card>
          <CardHeader><CardTitle>{selected ? "Selected account" : mode === "rings" && ring ? "Ring summary" : "Inspector"}</CardTitle></CardHeader>
          <CardContent>
            {selected && net ? <Inspector net={net} id={selected} /> : mode === "rings" && ring ? (
              <div className="space-y-3 text-sm">
                <dl className="grid grid-cols-2 gap-2">
                  <div className="rounded-md bg-surface p-2"><dt className="text-xs text-muted-foreground">Accounts</dt><dd className="tabular font-medium">{ring.size}</dd></div>
                  <div className="rounded-md bg-surface p-2"><dt className="text-xs text-muted-foreground">Moved</dt><dd className="tabular font-medium">{formatInrCompact(ring.total_inr)}</dd></div>
                </dl>
                <p className="text-xs text-muted-foreground">Most central (PageRank)</p>
                <ol className="space-y-1">{ring.central.map((c) => (
                  <li key={c.account_id}><button className="flex w-full justify-between rounded px-1 py-0.5 text-left hover:bg-muted" onClick={() => setSelected(c.account_id)}>
                    <span className="font-mono text-xs">{c.account_id}</span><span className="tabular text-xs text-muted-foreground">{c.pagerank.toFixed(3)} · {c.degree} links</span></button></li>))}
                </ol>
                <p className="text-xs text-muted-foreground">Click a node to inspect it and highlight its neighbourhood.</p>
              </div>
            ) : <p className="text-sm text-muted-foreground">Click a node to see its money flows and links.</p>}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
