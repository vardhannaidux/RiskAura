import { AttackLauncher } from "@/components/AttackLauncher";
import { LiveBadge } from "@/components/LiveBadge";
import { MapView } from "@/components/MapView";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useKpis, useLiveFeed } from "@/lib/live";
import { TXNS } from "@/lib/placeholder";

export default function ControlRoom() {
  const feed = useLiveFeed();
  const k = useKpis(feed.decisions);
  const tiles: [string, string][] = [
    ["Transactions / min", String(k.perMinute)],
    ["Declined", String(k.declined)],
    ["In review", String(k.inReview)],
    ["p99 latency", k.p99LatencyMs === null ? "—" : `${k.p99LatencyMs.toFixed(0)} ms`],
  ];
  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold">Control room</h1>
        <LiveBadge status={feed.status} />
      </div>
      <div className="grid gap-4 md:grid-cols-4">
        {tiles.map(([label, v]) => (
          <Card key={label}>
            <CardHeader><CardTitle>{label}</CardTitle></CardHeader>
            <CardContent className="text-2xl font-semibold">{v}</CardContent>
          </Card>
        ))}
      </div>
      {feed.alerts.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Alerts</CardTitle></CardHeader>
          <CardContent>
            <ul className="space-y-1 text-sm">
              {feed.alerts.slice(0, 10).map((a) => (
                <li key={a.alert_id}><span className="font-medium">{a.severity}</span> · {a.summary}</li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
      <Card>
        {/* decisions carry no coordinates yet, so the map still uses sample points */}
        <CardHeader><CardTitle>Map (sample data)</CardTitle></CardHeader>
        <CardContent><MapView txns={TXNS} /></CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Launch an attack</CardTitle></CardHeader>
        <CardContent><AttackLauncher compact /></CardContent>
      </Card>
    </div>
  );
}
