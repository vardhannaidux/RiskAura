import {
  Activity, BookOpen, Brain, Crosshair, FolderSearch, Gauge, LayoutDashboard, ListChecks, Network, type LucideIcon,
} from "lucide-react";
import type { Role } from "@/store/auth";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  group: "Monitor" | "Investigate" | "Operate" | "About";
  keywords: string;
  role?: Role;
}

/** The eight modules (plus the explainer). One source for sidebar, breadcrumbs and command palette. */
export const NAV: NavItem[] = [
  { to: "/", label: "Control room", icon: LayoutDashboard, group: "Monitor", keywords: "overview kpi live dashboard" },
  { to: "/transactions", label: "Transactions", icon: Activity, group: "Monitor", keywords: "payments explorer table search" },
  { to: "/system", label: "System health", icon: Gauge, group: "Monitor", keywords: "services kafka redis postgres latency lag" },
  { to: "/cases", label: "Cases", icon: ListChecks, group: "Investigate", keywords: "queue review label analyst" },
  { to: "/investigate", label: "Investigate", icon: FolderSearch, group: "Investigate", keywords: "account timeline devices shap" },
  { to: "/graph", label: "Graph intelligence", icon: Network, group: "Investigate", keywords: "mule rings network communities" },
  { to: "/models", label: "Models & MLOps", icon: Brain, group: "Operate", keywords: "champion challenger drift psi registry" },
  { to: "/attacks", label: "Attack simulator", icon: Crosshair, group: "Operate", keywords: "scenario launch fraud demo" },
  { to: "/overview", label: "How it works", icon: BookOpen, group: "About", keywords: "architecture docs" },
];
export const GROUPS = ["Monitor", "Investigate", "Operate", "About"] as const;

export function currentNav(pathname: string): NavItem | undefined {
  return NAV.find((n) => (n.to === "/" ? pathname === "/" : pathname.startsWith(n.to)));
}
