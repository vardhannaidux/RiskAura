import { Command } from "cmdk";
import { ArrowRight, Hash, LogOut, Moon, Search, Sun, User } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { setToken } from "@/lib/api";
import { useUiStore } from "@/store/ui";
import { NAV } from "./nav";

/** What a typed id most likely is, so the palette can jump straight to it. */
export function classifyQuery(q: string): { kind: "txn" | "account" | "case"; id: string } | null {
  const id = q.trim();
  if (!/^[A-Za-z0-9_.:-]{3,64}$/.test(id)) return null;
  if (/^C-/i.test(id)) return { kind: "case", id };
  if (/^T\d|^L|^txn/i.test(id) && id.length > 8) return { kind: "txn", id };
  if (/^[UXMS]\d|^U-/i.test(id)) return { kind: "account", id };
  return null;
}

export function CommandPalette() {
  const open = useUiStore((s) => s.paletteOpen);
  const set = useUiStore((s) => s.set);
  const theme = useUiStore((s) => s.theme);
  const navigate = useNavigate();
  const [q, setQ] = useState("");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        set({ paletteOpen: !useUiStore.getState().paletteOpen });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [set]);

  const go = (to: string) => {
    set({ paletteOpen: false });
    setQ("");
    navigate(to);
  };
  const hit = classifyQuery(q);
  const item = "flex cursor-pointer items-center gap-2 rounded-md px-2 py-2 text-sm aria-selected:bg-muted";

  return (
    <Dialog open={open} onOpenChange={(o) => set({ paletteOpen: o })}>
      <DialogContent title="Command palette" description="Jump to a page, an account, a transaction or a case."
        className="top-[20%] w-[min(94vw,36rem)] translate-y-0 p-0 [&>h2]:sr-only [&>p]:sr-only [&>div]:mt-0">
        <Command label="Command palette" className="flex flex-col" shouldFilter>
          <div className="flex items-center gap-2 border-b border-border px-3">
            <Search className="h-4 w-4 text-muted-foreground" aria-hidden />
            <Command.Input value={q} onValueChange={setQ} placeholder="Search pages, or paste a txn / account / case id…"
              className="h-12 w-full bg-transparent text-sm outline-none placeholder:text-muted-foreground" />
          </div>
          <Command.List className="max-h-80 overflow-y-auto p-2">
            <Command.Empty className="px-2 py-6 text-center text-sm text-muted-foreground">No matches.</Command.Empty>
            {hit && (
              <Command.Group heading="Open" className="text-xs text-muted-foreground [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1">
                <Command.Item value={`open ${q}`} className={item}
                  onSelect={() => go(hit.kind === "txn" ? `/transactions?txn=${encodeURIComponent(hit.id)}`
                    : hit.kind === "case" ? `/cases?case=${encodeURIComponent(hit.id)}`
                    : `/investigate?account=${encodeURIComponent(hit.id)}`)}>
                  <Hash className="h-4 w-4" aria-hidden />
                  Open {hit.kind === "txn" ? "transaction" : hit.kind} <span className="font-mono">{hit.id}</span>
                </Command.Item>
                <Command.Item value={`investigate ${q}`} className={item} onSelect={() => go(`/investigate?account=${encodeURIComponent(q.trim())}`)}>
                  <User className="h-4 w-4" aria-hidden />Investigate account <span className="font-mono">{q.trim()}</span>
                </Command.Item>
              </Command.Group>
            )}
            <Command.Group heading="Go to" className="text-xs text-muted-foreground [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1">
              {NAV.map((n) => (
                <Command.Item key={n.to} value={`${n.label} ${n.keywords}`} className={item} onSelect={() => go(n.to)}>
                  <n.icon className="h-4 w-4" aria-hidden />{n.label}
                  <ArrowRight className="ml-auto h-3.5 w-3.5 opacity-50" aria-hidden />
                </Command.Item>
              ))}
            </Command.Group>
            <Command.Group heading="Actions" className="text-xs text-muted-foreground [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1">
              <Command.Item value="toggle theme dark light" className={item}
                onSelect={() => { set({ theme: theme === "dark" ? "light" : "dark", paletteOpen: false }); }}>
                {theme === "dark" ? <Sun className="h-4 w-4" aria-hidden /> : <Moon className="h-4 w-4" aria-hidden />}
                Switch to {theme === "dark" ? "light" : "dark"} theme
              </Command.Item>
              <Command.Item value="sign out logout" className={item} onSelect={() => { set({ paletteOpen: false }); setToken(null); }}>
                <LogOut className="h-4 w-4" aria-hidden />Sign out
              </Command.Item>
            </Command.Group>
          </Command.List>
        </Command>
      </DialogContent>
    </Dialog>
  );
}
