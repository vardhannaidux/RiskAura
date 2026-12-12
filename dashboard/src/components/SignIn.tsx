import { useState } from "react";
import { Button } from "@/components/ui/button";
import { login } from "@/lib/api";

/** Username/password form; stores the JWT (shared by all services) on success. */
export function SignIn({ base, onSignedIn, hint }: { base: string; onSignedIn: () => void; hint?: string }) {
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    try {
      await login(base, user, pass);
      setPass("");
      setError(null);
      onSignedIn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-2" aria-label="Sign in">
      {hint && <p className="w-full text-sm text-muted-foreground">{hint}</p>}
      <input aria-label="Username" className="rounded-md border border-border bg-transparent px-2 py-1 text-sm"
        placeholder="username" value={user} onChange={(e) => setUser(e.target.value)} />
      <input aria-label="Password" type="password"
        className="rounded-md border border-border bg-transparent px-2 py-1 text-sm"
        placeholder="password" value={pass} onChange={(e) => setPass(e.target.value)} />
      <Button type="submit" size="sm">Sign in</Button>
      {error && <p role="alert" className="w-full text-sm text-red-500">{error}</p>}
    </form>
  );
}
