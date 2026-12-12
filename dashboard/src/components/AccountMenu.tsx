import { LogIn, LogOut, UserRound } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { API_URL, login, setToken, useSession } from "@/lib/api";

/** Header account control: one sign-in for the whole app (the JWT works on every service). */
export function AccountMenu() {
  const session = useSession();
  const [open, setOpen] = useState(false);
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (session) {
    return (
      <div className="flex items-center gap-3 text-sm">
        <span className="flex items-center gap-2" aria-label="Signed in user">
          <UserRound className="h-4 w-4 text-muted-foreground" aria-hidden />
          <span className="hidden font-medium sm:inline">{session.username}</span>
          <span className="rounded-full bg-primary/15 px-2 py-0.5 text-xs capitalize text-primary">{session.role}</span>
        </span>
        <Button variant="ghost" size="sm" onClick={() => setToken(null)} aria-label="Sign out">
          <LogOut className="h-4 w-4 sm:mr-1" aria-hidden /><span className="hidden sm:inline">Sign out</span>
        </Button>
      </div>
    );
  }

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    setBusy(true);
    try {
      await login(API_URL, user, pass);
      setPass("");
      setError(null);
      setOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="relative">
      <Button size="sm" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="dialog">
        <LogIn className="mr-1 h-4 w-4" aria-hidden /> Sign in
      </Button>
      {open && (
        <form
          onSubmit={submit}
          aria-label="Sign in"
          className="absolute right-0 z-20 mt-2 w-72 space-y-3 rounded-lg border border-border bg-card p-4 shadow-xl"
        >
          <p className="text-xs text-muted-foreground">Local dev users: admin, analyst, viewer.</p>
          <input aria-label="Username" autoFocus placeholder="username" value={user}
            onChange={(e) => setUser(e.target.value)}
            className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm" />
          <input aria-label="Password" type="password" placeholder="password" value={pass}
            onChange={(e) => setPass(e.target.value)}
            className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm" />
          {error && <p role="alert" className="text-xs text-danger">{error}</p>}
          <Button type="submit" size="sm" className="w-full" disabled={busy || !user || !pass}>
            {busy ? "Signing in…" : "Sign in"}
          </Button>
        </form>
      )}
    </div>
  );
}
