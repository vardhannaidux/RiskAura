import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { ApiError, ATTACK_API_URL, getToken, login } from "@/lib/api";
import { type AttackResult, KNOWN_SCENARIOS, label, launchAttack, listAttacks, MAX_COUNT } from "@/lib/attacks";

type Status =
  | { kind: "idle" }
  | { kind: "busy"; scenario: string }
  | { kind: "ok"; result: AttackResult }
  | { kind: "error"; message: string };

/** Launch simulator fraud scenarios into the live pipeline (POST /v1/attacks/{scenario}, analyst role). */
export function AttackLauncher({ compact = false }: { compact?: boolean }) {
  const [scenarios, setScenarios] = useState<string[]>([...KNOWN_SCENARIOS]);
  const [offline, setOffline] = useState(false);
  const [count, setCount] = useState(1);
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const [authed, setAuthed] = useState(Boolean(getToken()));
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");

  useEffect(() => {
    if (!authed) return;
    let alive = true;
    listAttacks()
      .then((s) => alive && (setScenarios(s), setOffline(false)))
      .catch((e) => {
        if (!alive) return;
        setOffline(true);
        if (e instanceof ApiError && e.status === 401) setAuthed(false);
      });
    return () => {
      alive = false;
    };
  }, [authed]);

  async function launch(scenario: string) {
    setStatus({ kind: "busy", scenario });
    try {
      setStatus({ kind: "ok", result: await launchAttack(scenario, count) });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setAuthed(false);
      setStatus({ kind: "error", message: e instanceof Error ? e.message : String(e) });
    }
  }

  async function signIn(ev: React.FormEvent) {
    ev.preventDefault();
    try {
      await login(ATTACK_API_URL, user, pass);
      setPass("");
      setAuthed(true);
      setStatus({ kind: "idle" });
    } catch (e) {
      setStatus({ kind: "error", message: e instanceof Error ? e.message : String(e) });
    }
  }

  if (!authed) {
    return (
      <form onSubmit={signIn} className="flex flex-wrap items-end gap-2" aria-label="Sign in to launch attacks">
        <input aria-label="Username" className="rounded-md border border-border bg-transparent px-2 py-1 text-sm"
          placeholder="analyst username" value={user} onChange={(e) => setUser(e.target.value)} />
        <input aria-label="Password" type="password"
          className="rounded-md border border-border bg-transparent px-2 py-1 text-sm"
          placeholder="password" value={pass} onChange={(e) => setPass(e.target.value)} />
        <Button type="submit" size="sm">Sign in</Button>
        {status.kind === "error" && <p role="alert" className="w-full text-sm text-red-500">{status.message}</p>}
      </form>
    );
  }

  const shown = compact ? scenarios.slice(0, 4) : scenarios;
  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2 text-sm">
        Incidents per launch
        <input aria-label="Incidents per launch" type="number" min={1} max={MAX_COUNT} value={count}
          onChange={(e) => setCount(Math.min(MAX_COUNT, Math.max(1, Number(e.target.value) || 1)))}
          className="w-16 rounded-md border border-border bg-transparent px-2 py-1" />
      </label>
      {offline && (
        <p className="text-sm text-muted-foreground">Attack API not reachable at {ATTACK_API_URL}; showing known scenarios.</p>
      )}
      <div className="flex flex-wrap gap-2">
        {shown.map((s) => (
          <Button key={s} variant="outline" size="sm" disabled={status.kind === "busy"} onClick={() => launch(s)}>
            {status.kind === "busy" && status.scenario === s ? "Launching…" : label(s)}
          </Button>
        ))}
      </div>
      {status.kind === "ok" && (
        <p role="status" className="text-sm">
          Launched {label(status.result.scenario)}: {status.result.incidents} incident(s),{" "}
          {status.result.transactions} transactions sent to the pipeline.
        </p>
      )}
      {status.kind === "error" && <p role="alert" className="text-sm text-red-500">{status.message}</p>}
    </div>
  );
}
