import { MapView } from "@/components/MapView";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { TXNS } from "@/lib/placeholder";

const ATTACKS = ["velocity_burst", "account_takeover", "mule_ring_layering", "impossible_travel"];

export default function ControlRoom() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Control room</h1>
      <div className="grid gap-4 md:grid-cols-4">
        {[["Transactions / min", "—"], ["Declined", "—"], ["In review", "—"], ["p99 latency", "—"]].map(([k, v]) => (
          <Card key={k}>
            <CardHeader><CardTitle>{k}</CardTitle></CardHeader>
            <CardContent className="text-2xl font-semibold">{v}</CardContent>
          </Card>
        ))}
      </div>
      <Card>
        <CardHeader><CardTitle>Live map (placeholder data)</CardTitle></CardHeader>
        <CardContent><MapView txns={TXNS} /></CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Launch an attack (POST /v1/attacks/&#123;scenario&#125;)</CardTitle></CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {ATTACKS.map((a) => <Button key={a} variant="outline" size="sm" disabled>{a}</Button>)}
        </CardContent>
      </Card>
    </div>
  );
}
