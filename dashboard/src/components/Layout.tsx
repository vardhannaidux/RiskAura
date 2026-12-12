import {
  Activity,
  BookOpen,
  Brain,
  Crosshair,
  FolderSearch,
  LayoutDashboard,
  ListChecks,
  Menu,
  Network,
  ShieldCheck,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { AccountMenu } from "@/components/AccountMenu";
import { LiveBadge } from "@/components/LiveBadge";
import { useLiveStatus } from "@/lib/live";
import { cn } from "@/lib/utils";

export const NAV = [
  { to: "/", label: "Control room", icon: LayoutDashboard, group: "Monitor" },
  { to: "/transactions", label: "Transactions", icon: Activity, group: "Monitor" },
  { to: "/cases", label: "Cases", icon: ListChecks, group: "Investigate" },
  { to: "/investigate", label: "Investigation", icon: FolderSearch, group: "Investigate" },
  { to: "/graph", label: "Mule rings", icon: Network, group: "Investigate" },
  { to: "/models", label: "Models", icon: Brain, group: "Operate" },
  { to: "/attacks", label: "Attack lab", icon: Crosshair, group: "Operate" },
  { to: "/overview", label: "How it works", icon: BookOpen, group: "About" },
] as const;

const GROUPS = ["Monitor", "Investigate", "Operate", "About"] as const;

export default function Layout() {
  const status = useLiveStatus();
  const { pathname } = useLocation();
  const current = NAV.find((n) => (n.to === "/" ? pathname === "/" : pathname.startsWith(n.to)));
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(false), [pathname]);   // close the phone drawer after navigating

  return (
    <div className="flex min-h-screen">
      {menuOpen && (
        <button aria-label="Close menu" className="fixed inset-0 z-30 bg-black/50 md:hidden" onClick={() => setMenuOpen(false)} />
      )}
      <aside
        id="main-menu"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex h-screen w-60 shrink-0 flex-col border-r border-border bg-card transition-transform duration-200 motion-reduce:transition-none",
          "md:sticky md:top-0 md:w-56 md:translate-x-0 md:bg-card/40",
          menuOpen ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <button aria-label="Close menu" onClick={() => setMenuOpen(false)}
          className="absolute right-3 top-5 rounded-md p-1 text-muted-foreground hover:bg-muted md:hidden">
          <X className="h-4 w-4" aria-hidden />
        </button>
        <div className="flex items-center gap-2 px-5 py-5">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-primary/15 text-primary">
            <ShieldCheck className="h-5 w-5" aria-hidden />
          </span>
          <div>
            <div className="text-sm font-semibold leading-tight">Risk Aura</div>
            <div className="text-[11px] text-muted-foreground">UPI fraud control room</div>
          </div>
        </div>
        <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-4" aria-label="Main">
          {GROUPS.map((g) => (
            <div key={g}>
              <div className="px-3 pb-1 text-[11px] font-medium uppercase tracking-wider text-muted-foreground/70">{g}</div>
              <div className="flex flex-col gap-0.5">
                {NAV.filter((n) => n.group === g).map((n) => (
                  <NavLink
                    key={n.to}
                    to={n.to}
                    end={n.to === "/"}
                    className={({ isActive }) =>
                      cn(
                        "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
                        isActive && "bg-primary/10 font-medium text-foreground",
                      )
                    }
                  >
                    <n.icon className="h-4 w-4" aria-hidden />
                    {n.label}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
        <div className="border-t border-border px-5 py-3 text-xs text-muted-foreground">
          Live feed <LiveBadge status={status} />
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex h-14 items-center justify-between gap-3 border-b border-border bg-background/80 px-4 backdrop-blur md:px-6">
          <div className="flex min-w-0 items-center gap-2 text-sm text-muted-foreground">
            <button aria-label="Open menu" aria-controls="main-menu" aria-expanded={menuOpen}
              onClick={() => setMenuOpen(true)} className="rounded-md p-1.5 hover:bg-muted md:hidden">
              <Menu className="h-5 w-5" aria-hidden />
            </button>
            <span className="hidden sm:inline">{current?.group} <span className="px-1">/</span></span>
            <span className="truncate text-foreground">{current?.label}</span>
          </div>
          <AccountMenu />
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 md:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
