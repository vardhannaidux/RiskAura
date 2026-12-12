import { type FormEvent, useEffect, useState } from "react";
import { RingGraph } from "@/components/RingGraph";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { type Investigation, loadInvestigation, type InvestigationSource } from "@/lib/investigation";
import { SAMPLE_INVESTIGATION } from "@/lib/investigation.sample";

/** Mule rings: the linked-account graph around one account (live when the case service answers, else a sample ring). */
export default function Graph() {
  const [draft, setDraft] = useState("");
  const [account, setAccount] = useState<string | null>(null);
  const [inv, setInv] = useState<Investigation>(SAMPLE_INVESTIGATION);
  const [source, setSource] = useState<InvestigationSource>("sample");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!account) return;
    let live = true;
    loadInvestigation(account).then((s) => {
      if (!live) return;
      setInv(s.data);
      setSource(s.source);
      setError(s.error);
    });
    return () => {
      live = false;
    };
  }, [account]);

  function submit(e: FormEvent) {
    e.preventDefault();
    const id = draft.trim();
    if (id) setAccount(id);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">Mule rings</h1>
        <span className="rounded-full border border-border px-2 py-0.5 text-xs">{source === "live" ? "Live" : "Sample ring"}</span>
      </div>
      <p className="text-sm text-muted-foreground">
        Accounts within two hops of the chosen account, linked by money moved or a shared device. Colours are
        communities found by label propagation.
      </p>
      <form onSubmit={submit} className="flex flex-wrap gap-2" aria-label="Choose account">
        <input
          aria-label="Account id"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Account id (blank = sample ring)"
          className="h-9 w-72 rounded-md border border-border bg-transparent px-3 text-sm"
        />
        <Button type="submit" variant="outline">Show graph</Button>
      </form>
      {error && <p role="status" className="text-sm text-muted-foreground">Case service unavailable ({error}); showing the sample ring.</p>}
      <Card>
        <CardHeader><CardTitle>{inv.account_id}</CardTitle></CardHeader>
        <CardContent>
          <RingGraph inv={inv} />
        </CardContent>
      </Card>
    </div>
  );
}
