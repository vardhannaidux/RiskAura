import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { Activity, Ban, Gauge, IndianRupee, ScanEye, ShieldCheck } from "lucide-react";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AlertList } from "@/components/AlertList";
import { DecisionStream } from "@/components/DecisionStream";
import { LiveBadge } from "@/components/LiveBadge";
import { EChart } from "@/components/charts/EChart";
import { tok } from "@/components/charts/tokens";
import { CountUp } from "@/components/shared/CountUp";
import { PageHeader } from "@/components/shared/PageHeader";
import { Empty, ErrorState } from "@/components/shared/States";
import { HealthBadge } from "@/components/shared/Status";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { formatInrCompact, formatMs, formatNumber, formatPct } from "@/lib/format";
import { geoTransactions, impossibleTravel, listTransactions, systemHealth } from "@/services/endpoints";
import { useLiveStore } from "@/store/live";
import { mixSeries, percentile, riskHistogram } from "./charts";
import { Scene } from "@/components/aura/Scene";
import { TiltCard } from "@/components/aura/TiltCard";

const GeoMap = lazy(() => import("@/features/geo/GeoMap"));

const TONE = {
  primary: "bg-primary/12 text-primary", ok: "bg-ok/12 text-ok", warn: "bg-warn/12 text-warn",
  danger: "bg-danger/12 text-danger", secondary: "bg-secondary/12 text-secondary", info: "bg-info/12 text-info",
} as const;

function Kpi({ label, value, fmt, icon: Icon, tone, hint }: {
  label: string; value: number | null; fmt: (v: number) => string; icon: typeof Activity; tone: keyof typeof TONE; hint: string;
}) {
  return (
    <TiltCard className="p-4">
      <div className="flex items-center justify-between text-sm text-muted-foreground">
        <span>{label}</span>
        <span className={`grid h-7 w-7 place-items-center rounded-md ${TONE[tone]}`}><Icon className="h-4 w-4" aria-hidden /></span>
      </div>
      <div className="mt-2 text-2xl font-bold tracking-tight tabular md:text-[1.8rem]">
        {value === null ? "—" : <CountUp value={value} format={fmt} />}
      </div>
      <p className="mt-1 text-xs text-muted-foreground">{hint}</p>
    </TiltCard>
  );
}

function useNow(ms: number) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(t);
  }, [ms]);
  return now;
}

export default function ControlRoomPage() {
  const status = useLiveStore((s) => s.status);
  const decisions = useLiveStore((s) => s.decisions);
  const alerts = useLiveStore((s) => s.alerts);
  const totals = useLiveStore((s) => s.totals);
  const now = useNow(5000);

  const health = useQuery({ queryKey: ["system-health"], queryFn: ({ signal }) => systemHealth({ signal }), refetchInterval: 20_000 });
  const declines = useQuery({
    queryKey: ["declines-24h"],
    queryFn: ({ signal }) => listTransactions({ page: 1, page_size: 200, decision: "DECLINE", since: Date.now() - 86_400_000, sort: "event_time", order: "desc" }, { signal }),
    refetchInterval: 30_000,
  });
  const geo = useQuery({ queryKey: ["geo", "recent"], queryFn: ({ signal }) => geoTransactions({ limit: 3000 }, { signal }), refetchInterval: 30_000 });
  const travel = useQuery({ queryKey: ["travel"], queryFn: ({ signal }) => impossibleTravel(50, { signal }), refetchInterval: 60_000 });

  const perMin = useMemo(() => decisions.filter((d) => now - d.decided_at <= 60_000).length, [decisions, now]);
  const p99 = useMemo(() => percentile(decisions.slice(0, 500).map((d) => d.latency_ms), 0.99), [decisions]);
  const blocked = declines.data ? declines.data.items.reduce((s, r) => s + r.amount, 0) : null;
  const flaggedRate = totals.decisions ? (totals.review + totals.decline) / totals.decisions : null;

  const mixOption = useMemo<EChartsOption>(() => {
    const s = mixSeries(decisions, now);
    const x = s.map((b) => new Date(b.t).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }));
    const line = (name: string, key: "approve" | "review" | "decline", color: string) => ({
      name, type: "line" as const, stack: "d", smooth: true, symbol: "none", data: s.map((b) => b[key]),
      lineStyle: { width: 1.5, color }, areaStyle: { color, opacity: 0.18 }, itemStyle: { color },
    });
    return {
      grid: { left: 36, right: 12, top: 30, bottom: 28 },
      tooltip: { trigger: "axis" },
      legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 10 },
      xAxis: { type: "category", data: x, boundaryGap: false },
      yAxis: { type: "value", minInterval: 1 },
      series: [line("Approve", "approve", tok("ok")), line("Review", "review", tok("warn")), line("Decline", "decline", tok("danger"))],
    };
  }, [decisions, now]);

  const riskOption = useMemo<EChartsOption>(() => {
    const bins = riskHistogram(decisions);
    return {
      grid: { left: 36, right: 12, top: 12, bottom: 28 },
      tooltip: { trigger: "axis", formatter: (p: unknown) => {
        const a = (p as { dataIndex: number; value: number }[])[0];
        return `Score ${(a.dataIndex / 20).toFixed(2)}–${((a.dataIndex + 1) / 20).toFixed(2)}: ${a.value}`;
      } },
      xAxis: { type: "category", data: bins.map((_, i) => (i / 20).toFixed(2)), axisLabel: { interval: 3 } },
      yAxis: { type: "value", minInterval: 1 },
      series: [{
        type: "bar", barCategoryGap: "15%",
        data: bins.map((v, i) => ({ value: v, itemStyle: { color: i >= 16 ? tok("danger") : i >= 7 ? tok("warn") : tok("ok"), borderRadius: [3, 3, 0, 0] } })),
        markLine: { symbol: "none", silent: true, lineStyle: { type: "dashed", color: tok("muted-foreground") },
          label: { color: tok("muted-foreground"), fontSize: 10 }, data: [{ xAxis: "0.35", name: "review" }, { xAxis: "0.80", name: "decline" }] },
      }],
    };
  }, [decisions]);

  return (
    <div className="space-y-6">
      <PageHeader art={<Scene name="aura" className="h-full w-full" energy={Math.min(1, perMin / 120)} alert={flaggedRate ?? 0} />} title="Control room" meta={<LiveBadge status={status} />}
        description="Every UPI payment as it is scored: approve, review or decline, with the reasons. Counts are since this page opened unless noted." />

      <section aria-label="Key metrics" className="grid grid-cols-2 gap-3 md:gap-4 xl:grid-cols-6">
        <Kpi label="Decisions" value={totals.decisions} fmt={(v) => formatNumber(Math.round(v))} icon={Activity} tone="primary" hint={`${perMin} in the last minute`} />
        <Kpi label="Approved" value={totals.approve} fmt={(v) => formatNumber(Math.round(v))} icon={ShieldCheck} tone="ok"
          hint={totals.decisions ? `${formatPct(totals.approve / totals.decisions)} approval rate` : "approval rate —"} />
        <Kpi label="In review" value={totals.review} fmt={(v) => formatNumber(Math.round(v))} icon={ScanEye} tone="warn" hint="sent to analysts" />
        <Kpi label="Declined" value={totals.decline} fmt={(v) => formatNumber(Math.round(v))} icon={Ban} tone="danger"
          hint={flaggedRate === null ? "flag rate —" : `${formatPct(flaggedRate)} flagged overall`} />
        <Kpi label="Recently blocked value" value={blocked} fmt={(v) => formatInrCompact(v)} icon={IndianRupee} tone="secondary"
          hint={declines.data ? `latest ${formatNumber(declines.data.items.length)} of ${formatNumber(declines.data.total)} declines (24 h)`
            : declines.isError ? "unavailable" : "loading…"} />
        <Kpi label="p99 latency" value={p99} fmt={(v) => formatMs(v)} icon={Gauge} tone="info" hint="engine time, target < 150 ms" />
      </section>

      <Card>
        <CardHeader>
          <CardTitle>Service health</CardTitle>
          <Link to="/system" className="text-xs text-primary hover:underline">Details</Link>
        </CardHeader>
        <CardContent>
          {health.isLoading ? <Skeleton className="h-8" /> : health.isError ? (
            <p className="text-sm text-danger">Health check unavailable: {(health.error as Error).message}</p>
          ) : health.data && (
            <ul className="flex flex-wrap gap-2" aria-label="Components">
              {[...health.data.services, ...health.data.dependencies].map((c) => (
                <li key={c.name} className="flex items-center gap-2 rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs">
                  <span className="font-medium capitalize">{c.name}</span>
                  <HealthBadge status={c.status} />
                  {c.latency_ms != null && <span className="tabular text-muted-foreground">{formatMs(c.latency_ms)}</span>}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader><CardTitle>Decisions over time (last 15 min, IST)</CardTitle></CardHeader>
          <CardContent>
            {decisions.length ? <EChart option={mixOption} height={240} label="Stacked line chart of approve, review and decline counts per 30 seconds" />
              : <Empty title="No decisions yet" action={<Link to="/attacks" className="text-sm text-primary hover:underline">Launch a scenario</Link>}>
                  Decisions stream in as transactions are scored.</Empty>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Risk distribution</CardTitle></CardHeader>
          <CardContent>
            {decisions.length ? <EChart option={riskOption} height={240} label="Histogram of risk scores with review and decline thresholds" />
              : <Empty title="No scores yet" />}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader>
            <CardTitle>Live decisions</CardTitle>
            <Link to="/transactions" className="text-xs text-primary hover:underline">Open explorer</Link>
          </CardHeader>
          <CardContent>
            {recentOr(decisions, <Empty title="Waiting for traffic">Launch a fraud scenario in the Attack simulator to see detections arrive here.</Empty>)}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Alerts</CardTitle></CardHeader>
          <CardContent>
            {alerts.length ? <AlertList alerts={alerts.slice(0, 10)} /> : <p className="text-sm text-muted-foreground">No alerts this session.</p>}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Transaction activity across India</CardTitle>
          {geo.data && <span className="text-xs text-muted-foreground">{formatNumber(geo.data.features.length)} most recent located payments</span>}
        </CardHeader>
        <CardContent>
          {geo.isError ? <ErrorState error={geo.error} onRetry={() => geo.refetch()} />
            : !geo.data ? <Skeleton className="h-80" />
            : geo.data.features.length === 0 ? <Empty title="No located transactions yet" />
            : <Suspense fallback={<Skeleton className="h-80" />}><GeoMap data={geo.data} travel={travel.data ?? []} /></Suspense>}
        </CardContent>
      </Card>
    </div>
  );
}

function recentOr(decisions: ReturnType<typeof useLiveStore.getState>["decisions"], empty: JSX.Element) {
  return decisions.length ? <DecisionStream decisions={decisions} limit={10} /> : empty;
}
