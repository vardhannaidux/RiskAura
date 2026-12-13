import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { TooltipProvider } from "@/components/ui/menu";
import { useAuthStore } from "@/store/auth";

/** A JWT whose claims the UI decodes (the services verify real ones; tests never reach them). */
export function fakeToken(role: "viewer" | "analyst" | "admin", sub: string = role): string {
  const b64 = (o: object) => btoa(JSON.stringify(o)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
  return `${b64({ alg: "HS256" })}.${b64({ sub, role, exp: Math.floor(Date.now() / 1000) + 3600 })}.sig`;
}

export function signIn(role: "viewer" | "analyst" | "admin") {
  useAuthStore.getState().setToken(fakeToken(role));
}

export function renderPage(ui: ReactElement, { path = "/", route = "/" }: { path?: string; route?: string } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[route]}>
          <Routes><Route path={path} element={ui} /><Route path="*" element={<div>elsewhere</div>} /></Routes>
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}
