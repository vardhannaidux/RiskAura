import { useMutation, useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import gsap from "gsap";
import { CheckCircle2, Crosshair, Loader2, Play, Send, ShieldAlert, Sigma } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { RoleGate } from "@/app/guards";
import { EChart } from "@/components/charts/EChart";
import { tok } from "@/components/charts/tokens";
import { DecisionStream } from "@/components/DecisionStream";
import { PageHeader } from "@/components/shared/PageHeader";
import { ErrorState, Loading } from "@/components/shared/States";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge, Input } from "@/components/ui/misc";
import { type AttackResult, KNOWN_SCENARIOS, launchAttack, MAX_COUNT } from "@/lib/attacks";
import { formatIst, formatMs, formatPct } from "@/lib/format";
import { prefersReducedMotion } from "@/lib/motion";
import type { DecisionEvent } from "@/lib/types";
import { cn } from "@/lib/utils";
import { attackScenarios } from "@/services/endpoints";
import { useLiveStore } from "@/store/live";
import { SCENARIO_INFO, scenarioTitle } from "./scenarios";
import { RadarHero } from "@/components/aura/heroes/RadarHero";
import { TiltCard } from "@/components/aura/TiltCard";

interface Launch { result: AttackResult; at: number }

export function progress(result: AttackResult, decisions: DecisionEvent[]) {
  const ids = new Set(result.txn_ids);
  const mine = decisions.filter((d) => ids.has(d.txn_id));
  const caught = mine.filter((d) => d.decision !== "APPROVE").length;
  const lat = mine.map((d) => d.latency_ms).sort((a, b) => a - b);
  return {
    sent: result.txn_ids.length || result.transactions, scored: mine.length, caught,
    declined: mine.filter((d) => d.decision === "DECLINE").length, mine,
    p50: lat.length ? lat[Math.floor(lat.length / 2)] : null,
  };
}

/** Pipeline stages for one launch; the bar fill animates with GSAP as transactions are scored. */
function Timeline({ launch, decisions }: { launch: Launch; decisions: DecisionEvent[] }) {
  const p = progress(launch.result, decisions);
  const bar = useRef<HTMLDivElement>(null);
  const pct = p.sent ? p.scored / p.sent : 0;
  useEffect(() => {
    if (!bar.current) return;
    if (prefersReducedMotion()) { bar.current.style.width = `${pct * 100}%`; return; }
    const t = gsap.to(bar.current, { width: `${pct * 100}%`, duration: 0.35, ease: "power2.out" });
    return () => { t.kill(); };
  }, [pct]);
  const done = p.sent > 0 && p.scored >= p.sent;
  const stages = [
    { label: "Injected", icon: Send, on: true, detail: `${p.sent} txns → Kafka` },
    { label: "Scored", icon: Sigma, on: p.scored > 0, detail: `${p.scored}/${p.sent}` },
    { label: "Flagged", icon: ShieldAlert, on: p.caught > 0, detail: `${p.caught} (${p.declined} declined)` },
    { label: "Complete", icon: CheckCircle2, on: done, detail: done ? `${formatPct(p.scored ? p.caught / p.scored : 0, 0)} caught` : "waiting…" },
  ];
  return (
    <Card>
      <CardContent className="space-y-3 pt-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-medium">
            {done ? <CheckCircle2 className="h-4 w-4 text-ok" aria-hidden /> : <Loader2 className="h-4 w-4 animate-spin text-muted-foreground motion-reduce:animate-none" aria-hidden />}
            {scenarioTitle(launch.result.scenario)}
            <span className="text-xs font-normal text-muted-foreground">{launch.result.incidents} incident(s) · {formatIst(launch.at, false)}</span>
          </div>
          <span aria-label="Attack outcome" className="text-sm"><b className="tabular">{p.caught}</b> of {p.scored} scored flagged</span>
        </div>
        <ol className="grid grid-cols-4 gap-2" aria-label="Pipeline stages">
          {stages.map((s) => (
            <li key={s.label} className={cn("rounded-md border p-2 text-xs transition-colors", s.on ? "border-primary/40 bg-primary/5" : "border-border opacity-60")}>
              <span className="flex items-center gap-1.5 font-medium"><s.icon className="h-3.5 w-3.5" aria-hidden />{s.label}</span>
              <span className="mt-0.5 block text-muted-foreground tabular">{s.detail}</span>
            </li>
          ))}
        </ol>
        <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label="Transactions scored" aria-valuemin={0} aria-valuemax={p.sent} aria-valuenow={p.scored}>
          <div ref={bar} className="h-full w-0 rounded-full bg-primary" />
        </div>
        {p.mine.length > 0 && <DecisionStream decisions={p.mine} limit={4} />}
      </CardContent>
    </Card>
  );
}

export default function AttackLabPage() {
  const scenarios = useQuery({ queryKey: ["scenarios"], queryFn: ({ signal }) => attackScenarios({ signal }), staleTime: 300_000 });
  const decisions = useLiveStore((s) => s.decisions);
  const [count, setCount] = useState(3);
  const [launches, setLaunches] = useState<Launch[]>([]);
  const launch = useMutation({
    mutationFn: (s: string) => launchAttack(s, count),
    onSuccess: (r) => { setLaunches((l) => [{ result: r, at: Date.now() }, ...l].slice(0, 12)); toast.success(`${scenarioTitle(r.scenario)} launched: ${r.transactions} transactions`); },
    onError: (e: Error) => toast.error(e.message),
  });
  const list = scenarios.data ?? (scenarios.isError ? [...KNOWN_SCENARIOS] : []);

  const results = useMemo(() => {
    const by = new Map<string, { sent: number; scored: number; caught: number; declined: number; runs: number; lat: number[] }>();
    for (const l of launches) {
      const p = progress(l.result, decisions);
      const r = by.get(l.result.scenario) ?? { sent: 0, scored: 0, caught: 0, declined: 0, runs: 0, lat: [] };
      r.sent += p.sent; r.scored += p.scored; r.caught += p.caught; r.declined += p.declined; r.runs += 1;
      r.lat.push(...p.mine.map((d) => d.latency_ms));
      by.set(l.result.scenario, r);
    }
    return [...by.entries()].map(([s, r]) => ({ s, ...r, rate: r.scored ? r.caught / r.scored : 0, p50: r.lat.sort((a, b) => a - b)[Math.floor(r.lat.length / 2)] ?? null }));
  }, [launches, decisions]);

  const compare = useMemo<EChartsOption | null>(() => results.length ? {
    grid: { left: 150, right: 50, top: 8, bottom: 24 }, tooltip: { trigger: "axis" },
    xAxis: { type: "value", max: 1, axisLabel: { formatter: (v: number) => `${Math.round(v * 100)}%` } },
    yAxis: { type: "category", data: results.map((r) => scenarioTitle(r.s)) },
    series: [{ type: "bar", barMaxWidth: 16, data: results.map((r) => ({ value: Number(r.rate.toFixed(3)),
      itemStyle: { color: r.rate >= 0.9 ? tok("ok") : r.rate >= 0.5 ? tok("warn") : tok("danger"), borderRadius: [0, 3, 3, 0] } })),
      label: { show: true, position: "right", color: tok("muted-foreground"), formatter: (p: { value?: unknown }) => `${Math.round(Number(p.value) * 100)}%` } }],
  } : null, [results]);

  return (
    <div className="space-y-4">
      <PageHeader art={<RadarHero />} title="Attack simulator"
        description="Inject a labelled fraud scenario into the live pipeline and watch it get detected. Every injected transaction is fraud, so caught = sent to review or declined." />
      <RoleGate need="analyst" fallback={<p className="rounded-md bg-warn/10 px-3 py-2 text-sm text-warn">Launching attacks needs the analyst role; you can watch results here.</p>}>
        <Card className="flex flex-wrap items-center gap-3 p-3">
          <label htmlFor="incidents" className="text-sm">Incidents per launch</label>
          <Input id="incidents" type="number" min={1} max={MAX_COUNT} value={count} className="w-20"
            onChange={(e) => setCount(Math.min(MAX_COUNT, Math.max(1, Number(e.target.value) || 1)))} />
          <span className="text-xs text-muted-foreground">1–{MAX_COUNT}. Each incident produces one or more transactions.</span>
        </Card>
      </RoleGate>

      {scenarios.isLoading ? <Loading rows={4} /> : scenarios.isError && <ErrorState error={scenarios.error} title="Attack API unreachable" />}
      <section aria-label="Scenarios" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {list.map((s) => {
          const info = SCENARIO_INFO[s];
          const busy = launch.isPending && launch.variables === s;
          return (
            <TiltCard key={s} className="flex h-full flex-col p-4">
              <div className="flex items-start justify-between gap-2">
                <h3 className="font-medium">{scenarioTitle(s)}</h3><Crosshair className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
              </div>
              <p className="mt-1 flex-1 text-sm text-muted-foreground">{info?.what ?? "Simulator scenario."}</p>
              {info && <p className="mt-2 text-xs text-muted-foreground">Should trip: <span className="text-foreground">{info.signal}</span></p>}
              <RoleGate need="analyst">
                <Button size="sm" className="mt-3 self-start" disabled={launch.isPending || scenarios.isError} onClick={() => launch.mutate(s)} aria-label={`Launch ${scenarioTitle(s)}`}>
                  {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : <Play className="h-3.5 w-3.5" aria-hidden />}{busy ? "Launching…" : "Launch"}
                </Button>
              </RoleGate>
            </TiltCard>
          );
        })}
      </section>

      {launches.length > 0 && (
        <div className="grid gap-4 xl:grid-cols-[1.3fr_1fr]">
          <section className="space-y-3" aria-label="Launches this session">
            <h2 className="text-sm font-medium text-muted-foreground">Live detection</h2>
            {launches.map((l) => <Timeline key={`${l.at}-${l.result.scenario}`} launch={l} decisions={decisions} />)}
          </section>
          <div className="space-y-4">
            <Card>
              <CardHeader><CardTitle>Caught rate by scenario</CardTitle></CardHeader>
              <CardContent>{compare && <EChart option={compare} height={Math.max(140, results.length * 34 + 40)} label="Caught rate per scenario" />}</CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>Detection results</CardTitle></CardHeader>
              <CardContent className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-muted-foreground"><tr><th className="py-1">Scenario</th><th>Runs</th><th>Scored</th><th>Caught</th><th>Declined</th><th>p50</th></tr></thead>
                  <tbody className="tabular">{results.map((r) => (
                    <tr key={r.s} className="border-t border-border"><td className="py-1.5">{scenarioTitle(r.s)}</td><td>{r.runs}</td><td>{r.scored}/{r.sent}</td>
                      <td><Badge tone={r.rate >= 0.9 ? "ok" : r.rate >= 0.5 ? "warn" : "danger"}>{formatPct(r.rate, 0)}</Badge></td><td>{r.declined}</td><td>{formatMs(r.p50)}</td></tr>))}</tbody>
                </table>
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
