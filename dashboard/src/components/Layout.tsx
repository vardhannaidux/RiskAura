import {
  Activity,
  BookOpen,
  Brain,
  Crosshair,
  FolderSearch,
  LayoutDashboard,
  ListChecks,
  Network,
  ShieldCheck,
} from "lucide-react";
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

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-56 shrink-0 flex-col border-r border-border bg-card/40">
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
        <header className="sticky top-0 z-10 flex h-14 items-center justify-between border-b border-border bg-background/80 px-6 backdrop-blur">
          <div className="text-sm text-muted-foreground">{current?.group} <span className="px-1">/</span>
            <span className="text-foreground">{current?.label}</span>
          </div>
          <AccountMenu />
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
