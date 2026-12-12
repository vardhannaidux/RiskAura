import { Activity, Ban, Gauge, ScanEye } from "lucide-react";
import { Link } from "react-router-dom";
import { AlertList } from "@/components/AlertList";
import { AttackLauncher } from "@/components/AttackLauncher";
import { DecisionStream } from "@/components/DecisionStream";
import { EmptyState } from "@/components/EmptyState";
import { LazyMap } from "@/components/LazyMap";
import { StatTile } from "@/components/StatTile";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useSession } from "@/lib/api";
import { useKpis, useLiveFeed } from "@/lib/live";
import { TXNS } from "@/lib/placeholder";
import { buckets, decisionMix } from "@/lib/series";

function MixBar({ mix }: { mix: ReturnType<typeof decisionMix> }) {
  const parts = [
    ["APPROVE", "bg-ok", mix.APPROVE],
    ["REVIEW", "bg-warn", mix.REVIEW],
    ["DECLINE", "bg-danger", mix.DECLINE],
  ] as const;
  return (
    <div className="space-y-2">
      <div className="flex h-2.5 overflow-hidden rounded-full bg-muted" aria-hidden>
        {parts.map(([k, c, v]) => <div key={k} className={c} style={{ width: `${v * 100}%` }} />)}
      </div>
      <dl className="flex gap-4 text-xs text-muted-foreground">
        {parts.map(([k, c, v]) => (
          <div key={k} className="flex items-center gap-1.5">
            <span className={`h-2 w-2 rounded-full ${c}`} aria-hidden />
            <dt className="capitalize">{k.toLowerCase()}</dt>
            <dd className="tabular-nums text-foreground">{(v * 100).toFixed(1)}%</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export default function ControlRoom() {
  const session = useSession();
  const feed = useLiveFeed();
  const k = useKpis(feed.decisions);
  const series = buckets(feed.decisions);
  const recent = feed.decisions;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Control room</h1>
          <p className="text-sm text-muted-foreground">Every UPI decision as it happens: approve, review or decline, with reasons.</p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:gap-4 xl:grid-cols-4">
        <StatTile label="Decisions / min" value={String(k.perMinute)} icon={Activity}
          hint="last 60 seconds" series={series.map((b) => b.total)} />
        <StatTile label="In review" value={String(k.inReview)} icon={ScanEye} tone="warn"
          hint="sent to analysts" series={series.map((b) => b.review)} />
        <StatTile label="Declined" value={String(k.declined)} icon={Ban} tone="danger"
          hint="blocked before money moved" series={series.map((b) => b.decline)} />
        <StatTile label="p99 decision latency" icon={Gauge} tone="ok"
          value={k.p99LatencyMs === null ? "—" : `${k.p99LatencyMs.toFixed(0)} ms`} hint="target under 150 ms" />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>Live decisions</CardTitle>
            {recent.length > 0 && <Link to="/transactions" className="text-xs text-primary hover:underline">See all</Link>}
          </CardHeader>
          <CardContent>
            {!session ? (
              <EmptyState title="Sign in to watch decisions live" action={false}>
                Use the Sign in button at the top right (local dev users: analyst, admin, viewer).
              </EmptyState>
            ) : recent.length === 0 ? (
              <EmptyState title="Waiting for traffic">
                No decisions yet. Launch a fraud scenario to send transactions through the pipeline.
              </EmptyState>
            ) : (
              <div className="space-y-4">
                <MixBar mix={decisionMix(recent)} />
                <DecisionStream decisions={recent} limit={8} />
              </div>
            )}
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader><CardTitle>Alerts</CardTitle></CardHeader>
            <CardContent>
              {feed.alerts.length ? <AlertList alerts={feed.alerts.slice(0, 8)} />
                : <p className="text-sm text-muted-foreground">No alerts. Declines, mule rings and drift show up here.</p>}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Quick attack</CardTitle></CardHeader>
            <CardContent><AttackLauncher compact /></CardContent>
          </Card>
        </div>
      </div>

      <Card>
        <CardHeader><CardTitle>Fraud hotspots (sample data)</CardTitle></CardHeader>
        <CardContent><LazyMap txns={TXNS} /></CardContent>
      </Card>
    </div>
  );
}
