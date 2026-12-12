import { AttackLauncher } from "@/components/AttackLauncher";
import { MapView } from "@/components/MapView";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { TXNS } from "@/lib/placeholder";

export default function Attacks() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Attack launcher</h1>
      <p className="text-sm text-muted-foreground">
        Inject a simulated fraud scenario into the live pipeline, then watch the decisions arrive on the map.
        Needs the analyst role.
      </p>
      <Card>
        <CardHeader><CardTitle>Scenarios</CardTitle></CardHeader>
        <CardContent><AttackLauncher /></CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Fraud map</CardTitle></CardHeader>
        <CardContent><MapView txns={TXNS} /></CardContent>
      </Card>
    </div>
  );
}
