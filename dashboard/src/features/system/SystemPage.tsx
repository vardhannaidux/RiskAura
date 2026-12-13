import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { Database, ExternalLink, Radio, RefreshCw, Server } from "lucide-react";
import { useMemo } from "react";
import { useShallow } from "zustand/react/shallow";
import { EChart } from "@/components/charts/EChart";
import { tok } from "@/components/charts/tokens";
import { LiveBadge } from "@/components/LiveBadge";
import { PageHeader } from "@/components/shared/PageHeader";
import { ErrorState, Loading } from "@/components/shared/States";
import { HealthBadge } from "@/components/shared/Status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatIst, formatMs, formatNumber, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";
import { type ComponentHealth, systemHealth, systemMetrics } from "@/services/endpoints";
import { useLiveStore } from "@/store/live";
import { PulseHero } from "@/components/aura/heroes/PulseHero";
import { TiltCard } from "@/components/aura/TiltCard";

const GRAFANA_URL = import.meta.env.VITE_GRAFANA_URL as string | undefined;

const METRIC_LABEL: Record<string, { label: string; fmt: (v: number) => string }> = {
  p99_latency_ms: { label: "p99 decision latency", fmt: formatMs },
  p99_latency_s: { label: "p99 decision latency", fmt: (v) => formatMs(v * 1000) },
  requests_per_s: { label: "Requests / s", fmt: (v) => v.toFixed(1) },
  error_rate: { label: "Error rate", fmt: (v) => `${(v * 100).toFixed(2)}%` },
  decisions_per_s: { label: "Decisions / s", fmt: (v) => v.toFixed(1) },
};

function ComponentCard({ c, icon: Icon }: { c: ComponentHealth; icon: typeof Server }) {
  return (
    <TiltCard className={cn("p-4", c.status === "down" && "ring-1 ring-danger/50", c.status === "degraded" && "ring-1 ring-warn/50")}>
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 font-medium capitalize"><Icon className="h-4 w-4 text-muted-foreground" aria-hidden />{c.name}</span>
        <HealthBadge status={c.status} />
      </div>
      <p className="mt-2 text-sm tabular text-muted-foreground">{c.latency_ms != null ? `responded in ${formatMs(c.latency_ms)}` : "no response time"}</p>
      {c.error && <p className="mt-1 break-words text-xs text-danger">{c.error}</p>}
    </TiltCard>
  );
}

export default function SystemPage() {
  const health = useQuery({ queryKey: ["system-health"], queryFn: ({ signal }) => systemHealth({ signal }), refetchInterval: 10_000 });
  const metrics = useQuery({ queryKey: ["system-metrics"], queryFn: ({ signal }) => systemMetrics({ signal }), refetchInterval: 15_000 });
  const live = useLiveStore(useShallow((s) => ({ status: s.status, last: s.lastMessageAt, reconnects: s.reconnects, connectedAt: s.connectedAt })));

  const lagOption = useMemo<EChartsOption | null>(() => {
    const g = health.data?.consumer_lag ?? [];
    if (!g.length) return null;
    return {
      grid: { left: 140, right: 40, top: 8, bottom: 24 },
      tooltip: { trigger: "axis" },
      xAxis: { type: "value", minInterval: 1 },
      yAxis: { type: "category", data: g.map((x) => x.group) },
      series: [{ type: "bar", data: g.map((x) => ({ value: x.lag, itemStyle: { color: x.lag > 1000 ? tok("danger") : x.lag > 100 ? tok("warn") : tok("ok"), borderRadius: [0, 3, 3, 0] } })),
        label: { show: true, position: "right", color: tok("muted-foreground"), fontSize: 11 }, barMaxWidth: 16 }],
    };
  }, [health.data]);

  const overall = health.data?.status;
  return (
    <div className="space-y-6">
      <PageHeader art={<PulseHero />} title="System health" description="Live checks of every service and dependency behind the pipeline, refreshed every 10 seconds."
        actions={<>
          {GRAFANA_URL && <Button asChild variant="outline" size="sm"><a href={GRAFANA_URL} target="_blank" rel="noreferrer noopener">Grafana <ExternalLink className="h-3.5 w-3.5" aria-hidden /></a></Button>}
          <Button variant="outline" size="sm" onClick={() => { health.refetch(); metrics.refetch(); }}>
            <RefreshCw className={cn("h-3.5 w-3.5", health.isFetching && "animate-spin")} aria-hidden />Refresh</Button>
        </>} />

      {health.isLoading ? <Loading rows={4} label="Checking services" /> : health.isError ? <ErrorState error={health.error} onRetry={() => health.refetch()} /> : health.data && (
        <>
          <div role="status" className={cn("flex flex-wrap items-center gap-3 rounded-lg border px-4 py-3",
            overall === "ok" ? "border-ok/30 bg-ok/5" : overall === "degraded" ? "border-warn/30 bg-warn/5" : "border-danger/30 bg-danger/5")}>
            <HealthBadge status={overall ?? "unknown"} />
            <span className="text-sm">{overall === "ok" ? "All systems operational." : overall === "degraded" ? "Some components are degraded; decisions may fall back to rules only." : "A critical dependency is down."}</span>
            <span className="ml-auto text-xs text-muted-foreground">checked {formatIst(health.data.checked_at, false)}</span>
          </div>

          <section aria-label="Services">
            <h2 className="mb-3 text-sm font-medium text-muted-foreground">Services</h2>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">{health.data.services.map((c) => <ComponentCard key={c.name} c={c} icon={Server} />)}</div>
          </section>
          <section aria-label="Dependencies">
            <h2 className="mb-3 text-sm font-medium text-muted-foreground">Data stores and streaming</h2>
            <div className="grid gap-3 sm:grid-cols-3">{health.data.dependencies.map((c) => <ComponentCard key={c.name} c={c} icon={Database} />)}</div>
          </section>
        </>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Kafka consumer lag (messages behind)</CardTitle></CardHeader>
          <CardContent>
            {lagOption ? <EChart option={lagOption} height={Math.max(120, (health.data?.consumer_lag.length ?? 1) * 34 + 40)} label="Bar chart of consumer lag per group" />
              : <p className="text-sm text-muted-foreground">{health.data ? "No consumer groups reported." : "—"}</p>}
            {health.data?.consumer_lag.length ? (
              <table className="sr-only"><caption>Consumer lag</caption><tbody>{health.data.consumer_lag.map((g) => <tr key={g.group}><td>{g.group}</td><td>{g.lag}</td></tr>)}</tbody></table>
            ) : null}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Live connection (this browser)</CardTitle></CardHeader>
          <CardContent>
            <dl className="grid grid-cols-[10rem_1fr] gap-y-2 text-sm">
              <dt className="flex items-center gap-2 text-muted-foreground"><Radio className="h-4 w-4" aria-hidden />WebSocket</dt><dd><LiveBadge status={live.status} /></dd>
              <dt className="text-muted-foreground">Last message</dt><dd className="tabular">{live.last ? timeAgo(live.last) : "none yet"}</dd>
              <dt className="text-muted-foreground">Connected since</dt><dd className="tabular">{live.connectedAt ? formatIst(live.connectedAt, false) : "—"}</dd>
              <dt className="text-muted-foreground">Reconnects</dt><dd className="tabular">{formatNumber(live.reconnects)}</dd>
            </dl>
            <p className="mt-3 text-xs text-muted-foreground">The server sends a heartbeat after 20 s of silence; 45 s without any message triggers a reconnect.</p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle>Prometheus metrics</CardTitle></CardHeader>
        <CardContent>
          {metrics.isLoading ? <Loading rows={2} /> : metrics.isError ? <ErrorState error={metrics.error} /> : metrics.data && (
            metrics.data.available ? (
              <dl className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {Object.entries(metrics.data.values).map(([k, v]) => {
                  const m = METRIC_LABEL[k] ?? { label: k.replace(/_/g, " "), fmt: (x: number) => x.toFixed(2) };
                  return (
                    <div key={k} className="rounded-md border border-border bg-surface p-3">
                      <dt className="text-xs text-muted-foreground">{m.label}</dt>
                      <dd className="mt-1 text-xl font-semibold tabular">{v === null ? "—" : m.fmt(v)}</dd>
                    </div>
                  );
                })}
              </dl>
            ) : <p className="text-sm text-muted-foreground">Not available: {metrics.data.reason}. Start the monitoring profile (Prometheus) and set PROMETHEUS_URL on the gateway.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
