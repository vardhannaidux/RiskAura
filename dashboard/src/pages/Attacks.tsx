import { useState } from "react";
import { AttackLauncher } from "@/components/AttackLauncher";
import { AttackTracker } from "@/components/AttackTracker";
import { LazyMap } from "@/components/LazyMap";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { AttackResult } from "@/lib/attacks";
import { useLiveFeed } from "@/lib/live";
import { TXNS } from "@/lib/placeholder";

interface Launch {
  result: AttackResult;
  at: number;
}

export default function Attacks() {
  const feed = useLiveFeed();
  const [launches, setLaunches] = useState<Launch[]>([]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Attack lab</h1>
        <p className="text-sm text-muted-foreground">
          Inject a labelled fraud scenario into the live pipeline and watch each transaction get scored. Every
          injected transaction is fraud, so &ldquo;caught&rdquo; is the share sent to review or declined. Needs the analyst role.
        </p>
      </div>
      <Card>
        <CardHeader><CardTitle>Scenarios</CardTitle></CardHeader>
        <CardContent>
          <AttackLauncher onLaunched={(result) => setLaunches((l) => [{ result, at: Date.now() }, ...l].slice(0, 6))} />
        </CardContent>
      </Card>
      {launches.length > 0 && (
        <section className="space-y-3" aria-label="Launched attacks">
          <h2 className="text-sm font-medium text-muted-foreground">Launched this session</h2>
          {launches.map((l) => (
            <AttackTracker key={`${l.at}-${l.result.scenario}`} result={l.result} decisions={feed.decisions} at={l.at} />
          ))}
        </section>
      )}
      <Card>
        <CardHeader><CardTitle>Fraud hotspots (sample data)</CardTitle></CardHeader>
        <CardContent><LazyMap txns={TXNS} /></CardContent>
      </Card>
    </div>
  );
}
