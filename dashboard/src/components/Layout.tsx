import { NavLink, Outlet } from "react-router-dom";
import { cn } from "@/lib/utils";

export const NAV = [
  { to: "/", label: "Control room" },
  { to: "/transactions", label: "Transactions" },
  { to: "/cases", label: "Cases" },
  { to: "/graph", label: "Mule rings" },
  { to: "/investigate", label: "Investigation" },
  { to: "/models", label: "Models" },
  { to: "/attacks", label: "Attack launcher" },
  { to: "/overview", label: "Overview" },
] as const;

export default function Layout() {
  return (
    <div className="flex min-h-screen">
      <aside className="w-52 shrink-0 border-r border-border p-4">
        <div className="mb-6 text-lg font-semibold">Risk Aura</div>
        <nav className="flex flex-col gap-1">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === "/"}
              className={({ isActive }) =>
                cn("rounded-md px-3 py-2 text-sm hover:bg-muted", isActive && "bg-muted font-medium")
              }
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="flex-1 p-6">
        <Outlet />
      </main>
    </div>
  );
}
