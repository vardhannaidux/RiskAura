import { MapView } from "@/components/MapView";
import { AttackLauncher } from "@/components/AttackLauncher";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { TXNS } from "@/lib/placeholder";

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
        <CardHeader><CardTitle>Launch an attack</CardTitle></CardHeader>
        <CardContent><AttackLauncher compact /></CardContent>
      </Card>
    </div>
  );
}
