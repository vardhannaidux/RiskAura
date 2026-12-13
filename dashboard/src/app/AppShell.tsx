import { AnimatePresence, motion } from "framer-motion";
import { ChevronsLeft, ChevronsRight, Menu, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { AuraLogo } from "@/components/aura/AuraLogo";
import { AuroraBackground } from "@/components/aura/AuroraBackground";
import { Reveal } from "@/components/aura/Reveal";
import { LiveBadge } from "@/components/LiveBadge";
import { Tip } from "@/components/ui/menu";
import { prefersReducedMotion } from "@/lib/motion";
import { cn } from "@/lib/utils";
import { hasRole, useAuthStore } from "@/store/auth";
import { useLiveStore } from "@/store/live";
import { useUiStore } from "@/store/ui";
import { CommandPalette } from "./CommandPalette";
import { currentNav, GROUPS, NAV } from "./nav";
import { NotificationCenter } from "./NotificationCenter";
import { ProfileMenu } from "./ProfileMenu";

function Sidebar({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const role = useAuthStore((s) => s.session?.role);
  const status = useLiveStore((s) => s.status);
  return (
    <div className="flex h-full flex-col">
      <div className={cn("flex items-center gap-2 py-5", collapsed ? "justify-center px-2" : "px-5")}>
        <AuraLogo size={36} animated />
        {!collapsed && (
          <div className="leading-tight">
            <div className="text-aurora text-[0.95rem] font-bold tracking-tight">Risk Aura</div>
            <div className="text-2xs text-muted-foreground">UPI fraud intelligence</div>
          </div>
        )}
      </div>
      <nav aria-label="Main" className="flex-1 space-y-5 overflow-y-auto px-3 pb-4">
        {GROUPS.map((g) => (
          <div key={g}>
            {!collapsed && <div className="px-3 pb-1 text-2xs font-medium uppercase tracking-wider text-muted-foreground/70">{g}</div>}
            <div className="flex flex-col gap-0.5">
              {NAV.filter((n) => n.group === g && (!n.role || hasRole(role, n.role))).map((n) => {
                const link = (
                  <NavLink key={n.to} to={n.to} end={n.to === "/"} onClick={onNavigate} aria-label={collapsed ? n.label : undefined}
                    className={({ isActive }) => cn(
                      "group relative flex items-center gap-2.5 rounded-md px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
                      collapsed && "justify-center px-2",
                      isActive && "bg-gradient-to-r from-primary/20 via-secondary/10 to-transparent font-medium text-foreground shadow-[inset_0_0_0_1px_hsl(var(--primary)/0.25)] before:absolute before:inset-y-1.5 before:left-0 before:w-[3px] before:rounded-full before:bg-aurora",
                    )}>
                    <n.icon className="h-4 w-4 shrink-0" aria-hidden />
                    {!collapsed && n.label}
                  </NavLink>
                );
                return collapsed ? <Tip key={n.to} label={n.label} side="right">{link}</Tip> : link;
              })}
            </div>
          </div>
        ))}
      </nav>
      <div className={cn("border-t border-border py-3 text-xs text-muted-foreground", collapsed ? "px-2 text-center" : "px-5")}>
        {collapsed ? <LiveBadge status={status} /> : <>Live feed <LiveBadge status={status} /></>}
      </div>
    </div>
  );
}

export default function AppShell() {
  const { pathname } = useLocation();
  const current = currentNav(pathname);
  const collapsed = useUiStore((s) => s.sidebarCollapsed);
  const set = useUiStore((s) => s.set);
  const [mobileOpen, setMobileOpen] = useState(false);
  useEffect(() => setMobileOpen(false), [pathname]);
  useEffect(() => {
    document.title = current ? `${current.label} · Risk Aura` : "Risk Aura";
  }, [current]);
  const reduced = prefersReducedMotion();

  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[60] focus:rounded-md focus:bg-primary focus:px-3 focus:py-2 focus:text-primary-foreground">
        Skip to content
      </a>
      {/* desktop sidebar */}
      <AuroraBackground />
      <aside className={cn("sticky top-0 hidden h-screen shrink-0 border-r border-border/60 bg-surface/40 backdrop-blur-2xl transition-[width] duration-200 md:block",
        collapsed ? "w-[4.25rem]" : "w-60")}>
        <Sidebar collapsed={collapsed} />
        <button onClick={() => set({ sidebarCollapsed: !collapsed })} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="absolute -right-3 top-6 grid h-6 w-6 place-items-center rounded-full border border-border bg-elevated text-muted-foreground shadow hover:text-foreground">
          {collapsed ? <ChevronsRight className="h-3.5 w-3.5" aria-hidden /> : <ChevronsLeft className="h-3.5 w-3.5" aria-hidden />}
        </button>
      </aside>
      {/* phone drawer */}
      <AnimatePresence>
        {mobileOpen && (
          <>
            <motion.button aria-label="Close menu" className="fixed inset-0 z-30 bg-black/50 md:hidden" onClick={() => setMobileOpen(false)}
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
            <motion.aside id="main-menu" className="fixed inset-y-0 left-0 z-40 w-64 border-r border-border bg-surface/95 backdrop-blur-2xl md:hidden"
              initial={{ x: reduced ? 0 : -260 }} animate={{ x: 0 }} exit={{ x: reduced ? 0 : -260 }} transition={{ duration: 0.2 }}>
              <button aria-label="Close menu" onClick={() => setMobileOpen(false)} className="absolute right-3 top-5 rounded-md p-1 text-muted-foreground hover:bg-muted">
                <X className="h-4 w-4" aria-hidden />
              </button>
              <Sidebar collapsed={false} onNavigate={() => setMobileOpen(false)} />
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-border/60 bg-background/40 px-4 backdrop-blur-2xl md:px-6">
          <button aria-label="Open menu" aria-controls="main-menu" aria-expanded={mobileOpen} onClick={() => setMobileOpen(true)}
            className="rounded-md p-1.5 text-muted-foreground hover:bg-muted md:hidden">
            <Menu className="h-5 w-5" aria-hidden />
          </button>
          <nav aria-label="Breadcrumb" className="min-w-0 text-sm">
            <ol className="flex items-center gap-1.5 text-muted-foreground">
              <li className="hidden sm:block">{current?.group ?? "Risk Aura"}</li>
              <li aria-hidden className="hidden sm:block">/</li>
              <li aria-current="page" className="truncate font-medium text-foreground">{current?.label ?? "Not found"}</li>
            </ol>
          </nav>
          <div className="ml-auto flex items-center gap-1">
            <button onClick={() => set({ paletteOpen: true })} aria-label="Search and commands (Ctrl+K)"
              className="flex h-9 items-center gap-2 rounded-full border border-border/70 bg-surface/50 px-3.5 text-sm text-muted-foreground backdrop-blur transition-colors hover:border-primary/50 hover:text-foreground md:w-72">
              <Search className="h-4 w-4" aria-hidden />
              <span className="hidden md:inline">Search or jump to…</span>
              <kbd className="ml-auto hidden rounded border border-border px-1.5 text-2xs md:inline">Ctrl K</kbd>
            </button>
            <NotificationCenter />
            <ProfileMenu />
          </div>
        </header>
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[1600px] flex-1 p-4 focus:outline-none md:p-6">
          <Reveal key={pathname} routeKey={pathname}><Outlet /></Reveal>
        </main>
      </div>
      <CommandPalette />
    </div>
  );
}
