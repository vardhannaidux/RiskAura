import type { ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { currentNav } from "@/app/nav";
import { PageHero } from "@/components/aura/PageHero";

/** Page title banner (Aurora hero). The eyebrow is the page's navigation group; `art` is its illustration. */
export function PageHeader({ title, description, actions, meta, art, eyebrow }: {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  meta?: ReactNode;
  art?: ReactNode;
  eyebrow?: string;
}) {
  const { pathname } = useLocation();
  return <PageHero eyebrow={eyebrow ?? currentNav(pathname)?.group ?? "Risk Aura"} title={title} description={description} actions={actions} meta={meta} art={art} />;
}
