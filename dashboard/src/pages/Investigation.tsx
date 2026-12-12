import { type FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { RingGraph } from "@/components/RingGraph";
import { SignIn } from "@/components/SignIn";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, getToken } from "@/lib/api";
import { CASE_API_URL } from "@/lib/cases";
import { fetchInvestigation, type Investigation as Inv } from "@/lib/investigation";
import { MOTION_MS, prefersReducedMotion } from "@/lib/motion";

const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;
const time = (ms: number) => new Date(ms).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

export default function Investigation() {
  const [params, setParams] = useSearchParams();
  const [authed, setAuthed] = useState(Boolean(getToken()));
  const [draft, setDraft] = useState(params.get("account") ?? "");
  const account = params.get("account");
  const [inv, setInv] = useState<Inv | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!authed || !account) return;
    let live = true;
    setLoading(true);
    fetchInvestigation(account)
      .then((d) => live && (setInv(d), setError(null)))
      .catch((e: unknown) => {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) setAuthed(false);
        setInv(null);
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [authed, account]);

  function submit(e: FormEvent) {
    e.preventDefault();
    const id = draft.trim();
    if (id) setParams({ account: id });
  }

  if (!authed) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold">Investigation</h1>
        <SignIn base={CASE_API_URL} hint="Sign in to investigate an account." onSignedIn={() => setAuthed(true)} />
      </div>
    );
  }

  const layers = inv?.reason_codes ? Object.entries(inv.reason_codes.layer_scores).sort((a, b) => b[1] - a[1]) : [];
  const reduced = prefersReducedMotion();

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Investigation</h1>
      <form onSubmit={submit} className="flex flex-wrap gap-2" aria-label="Find account">
        <input
          aria-label="Account id"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Account id"
          className="h-9 w-64 rounded-md border border-border bg-transparent px-3 text-sm"
        />
        <Button type="submit">Investigate</Button>
      </form>
      {error && <p role="alert" className="text-sm text-red-500">{error}</p>}
      {loading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {!account && !loading && <p className="text-sm text-muted-foreground">Enter an account id to see its timeline, devices and linked accounts.</p>}

      {inv && (
        <>
          <p className="text-sm text-muted-foreground">
            {inv.account_id} · role {inv.role}
            {inv.masked ? " · PII masked" : ""}
            {inv.truncated ? " · timeline truncated" : ""}
          </p>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader><CardTitle>Timeline</CardTitle></CardHeader>
              <CardContent>
                {inv.timeline.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No transactions.</p>
                ) : (
                  <table className="w-full text-sm">
                    <thead className="text-left text-muted-foreground">
                      <tr><th className="py-1">When</th><th>Dir</th><th>Counterparty</th><th className="text-right">Amount</th><th>Decision</th></tr>
                    </thead>
                    <tbody>
                      {inv.timeline.map((t) => (
                        <tr key={t.txn_id} className="border-t border-border">
                          <td className="py-1">{time(t.at)}</td>
                          <td>{t.direction}</td>
                          <td className="font-mono text-xs">{t.counterparty}</td>
                          <td className="text-right">{inr(t.amount)}</td>
                          <td>{t.decision ?? "—"}{t.risk_score != null ? ` (${t.risk_score.toFixed(2)})` : ""}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle>Devices</CardTitle></CardHeader>
              <CardContent>
                {inv.devices.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No devices seen.</p>
                ) : (
                  <ul className="space-y-2 text-sm">
                    {inv.devices.map((d) => (
                      <li key={d.device_id}>
                        <span className="font-mono text-xs">{d.device_id}</span> · seen on {d.accounts_seen} account(s)
                        {d.other_accounts.length > 0 && <div className="text-muted-foreground">also: {d.other_accounts.join(", ")}</div>}
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader><CardTitle>Why the latest decision was made</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              {inv.reason_codes ? (
                <>
                  <p className="text-sm">
                    {inv.reason_codes.decision} · score {inv.reason_codes.risk_score.toFixed(2)} · txn {inv.reason_codes.txn_id}
                  </p>
                  <ul className="list-disc pl-5 text-sm">
                    {inv.reason_codes.codes.map((c) => <li key={c}>{c}</li>)}
                  </ul>
                  {layers.length > 0 && (
                    <div className="space-y-1" aria-label="Layer score bars">
                      <p className="text-xs text-muted-foreground">Layer scores (no per-feature SHAP is stored yet)</p>
                      {layers.map(([name, v]) => (
                        <div key={name} className="flex items-center gap-2 text-xs">
                          <span className="w-36 shrink-0">{name}</span>
                          <div className="h-3 flex-1 rounded bg-muted">
                            <div
                              className="h-3 rounded bg-primary"
                              style={{ width: `${Math.max(0, Math.min(1, v)) * 100}%`, transition: reduced ? "none" : `width ${MOTION_MS}ms ease-out` }}
                            />
                          </div>
                          <span className="w-10 text-right">{v.toFixed(2)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="text-sm text-muted-foreground">No decided transactions.</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>Linked accounts (≤ {inv.linked_accounts.max_hops} hops)</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              <RingGraph inv={inv} />
              <ul className="grid gap-1 text-sm md:grid-cols-2">
                {inv.linked_accounts.nodes.map((n) => (
                  <li key={n.account_id} className="flex justify-between">
                    <span className="font-mono text-xs">{n.account_id}</span>
                    <span className="text-muted-foreground">{n.hops === 0 ? "subject" : `${n.hops} hop${n.hops > 1 ? "s" : ""}`}</span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
